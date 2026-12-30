"""
株価の取得（yfinance）と、銘柄名⇔コードの対応表（JPX の上場銘柄一覧）。
GitHub Actions 上で実行する前提。
"""

from __future__ import annotations

import io
import time
import unicodedata
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

ROOT = Path(__file__).resolve().parent.parent
JPX_URL = "https://www.jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xlsx"
TICKERS_CSV = ROOT / "config" / "tickers.csv"

N225 = "^N225"
TOPIX_ETF = "1306.T"  # TOPIX は yfinance で取れないので、連動 ETF で代わりにする


def _norm_name(s: object) -> str:
    return unicodedata.normalize("NFKC", str(s or "")).replace(" ", "").strip()


def load_names() -> dict[str, str]:
    """コード → 銘柄名。JPX から取れなければリポジトリ内の予備の一覧を使う。"""
    try:
        resp = requests.get(JPX_URL, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        df = pd.read_excel(io.BytesIO(resp.content))
        df = df.rename(columns={"コード": "code", "銘柄名": "name", "33業種区分": "sector"})
        df = df[df["sector"] != "-"]
        out = {str(c).strip(): unicodedata.normalize("NFKC", str(n)).strip() for c, n in zip(df["code"], df["name"])}
        print(f"[names] JPX から {len(out)} 銘柄")
        return out
    except Exception as exc:  # noqa: BLE001
        print(f"[names] JPX を読めませんでした（{exc}）。予備の一覧を使います")
        df = pd.read_csv(TICKERS_CSV, encoding="utf-8-sig")
        return {
            str(t).removesuffix(".T"): unicodedata.normalize("NFKC", str(n)).strip()
            for t, n in zip(df["ticker"], df["name"])
        }


def _drop_glitches(s: pd.Series) -> pd.Series:
    """1 日で 3 倍超・3 分の 1 未満の動きはデータ異常とみなし、それより後ろだけ残す（stock-app の知見）。"""
    if len(s) < 2:
        return s
    ratio = s / s.shift(1)
    bad = (ratio > 3) | (ratio < 1 / 3)
    if not bad.any():
        return s
    return s.loc[s.index >= bad[bad].index[-1]]


def fix_splits(s: pd.Series) -> pd.Series:
    """ETF などで分割・併合が株価に反映されていないとき、それより前の値を割り戻してつなぐ。
    1 日で 3 倍超・3 分の 1 未満の動きは指数連動の ETF ではありえないので、分割とみなす（TOPIX の物差し用）。"""
    if len(s) < 2:
        return s
    s = s.copy()
    ratio = s / s.shift(1)
    for day in ratio[(ratio > 3) | (ratio < 1 / 3)].index:
        k = float(s.shift(1).loc[day] / s.loc[day])   # 分割前 ÷ 分割後（10 分割なら約 10）
        k = round(k) if k >= 1 else 1 / round(1 / k)
        s.loc[s.index < day] = s.loc[s.index < day] / k
        print(f"[prices] {day:%Y-%m-%d} に分割（{k:g}）があったとみなし、それより前の値を割り戻しました")
    return s


def split_list(col: pd.Series) -> list:
    """Yahoo の分割の列（ない日は 0）→ [[日付, 倍率], …]。5 分割なら 5、10 株を 1 株に併合なら 0.1。"""
    col = col.dropna()
    return [[f"{pd.Timestamp(d):%Y-%m-%d}", round(float(k), 6)] for d, k in col.items()
            if 0.01 <= k <= 100 and abs(k - 1) > 0.01]


def merge_splits(prev: dict[str, list], got: dict[str, list], since: str) -> dict[str, list]:
    """今回取れた分割に、取得期間（since〜）より前の分を前回の結果から足す。取れなかった銘柄は前回のまま。
    期間が過ぎても消えないので、長く持っている株の株数・取得単価がずれない。"""
    out = dict(prev)
    for t, xs in got.items():
        code = t.removesuffix(".T")
        out[code] = sorted([x for x in prev.get(code, []) if x[0] < since] + xs)
    return {c: xs for c, xs in sorted(out.items()) if xs}


def download_closes(tickers: list[str], period: str = "2y",
                    volumes: dict[str, pd.Series] | None = None,
                    start: str | None = None, adjust: bool = True,
                    splits: dict[str, list] | None = None,
                    gaps: dict[str, pd.Series] | None = None) -> dict[str, pd.Series]:
    """終値（分割・配当調整済み）をまとめて取る。取れなかった銘柄は 1 回だけ取り直す。
    volumes に dict を渡すと、出来高もそこに入れる（初動の判定に使う）。
    splits に dict を渡すと、株式分割（日付と倍率）もそこに入れる（保有の株数・取得単価を直すため）。
    gaps に dict を渡すと、寄り付き ÷ 終値（同じ日）もそこに入れる（翌朝の寄りで買った場合の計算に使う）。
    start を渡すと period の代わりにその日から。adjust=False なら配当の調整をしない（分割だけ反映した実際の値段）。"""
    span = {"start": start} if start else {"period": period}
    result: dict[str, pd.Series] = {}

    def run(batch: list[str]) -> None:
        for attempt in range(3):
            try:
                raw = yf.download(batch, **span, interval="1d", auto_adjust=adjust,
                                  actions=splits is not None,
                                  group_by="column", threads=True, progress=False)
                break
            except Exception as exc:  # noqa: BLE001 — レート制限などは待って再試行
                wait = 20 * (attempt + 1)
                print(f"[prices] 取得エラー（{exc}）。{wait} 秒待って再試行")
                time.sleep(wait)
        else:
            return
        if raw is None or raw.empty:
            return
        if isinstance(raw.columns, pd.MultiIndex):
            lv0 = raw.columns.get_level_values(0)
            closes = raw["Close"] if "Close" in lv0 else raw.xs("Close", axis=1, level=1)
        else:
            closes = raw[["Close"]].rename(columns={"Close": batch[0]})
        vols = None
        if volumes is not None:
            try:
                if isinstance(raw.columns, pd.MultiIndex):
                    vols = raw["Volume"] if "Volume" in lv0 else raw.xs("Volume", axis=1, level=1)
                else:
                    vols = raw[["Volume"]].rename(columns={"Volume": batch[0]})
            except KeyError:
                vols = None
        if splits is not None and isinstance(raw.columns, pd.MultiIndex) and "Stock Splits" in lv0:
            for t, col in raw["Stock Splits"].items():
                splits[str(t)] = split_list(col)
        opens = raw["Open"] if gaps is not None and isinstance(raw.columns, pd.MultiIndex) and "Open" in lv0 else None
        for t in closes.columns:
            if opens is not None and t in opens.columns:
                g = (opens[t].where(opens[t] > 0) / closes[t].where(closes[t] > 0)).dropna()
                gi = pd.to_datetime(g.index)
                g.index = (gi.tz_localize(None) if gi.tz is not None else gi).normalize()
                gaps[str(t)] = g.astype(float)
            s = closes[t].dropna()
            s = s[s > 0]
            # TOPIX の ETF は物差しに 1 年以上の値が要るので、分割は切り捨てずにつなぐ
            s = fix_splits(s) if str(t) == TOPIX_ETF else _drop_glitches(s)
            if len(s) < 30:
                continue
            idx = pd.to_datetime(s.index)
            if idx.tz is not None:
                idx = idx.tz_localize(None)
            s.index = idx.normalize()
            result[str(t)] = s.astype(float)
            if vols is not None and t in vols.columns:
                v = vols[t].dropna()
                vi = pd.to_datetime(v.index)
                if vi.tz is not None:
                    vi = vi.tz_localize(None)
                v.index = vi.normalize()
                volumes[str(t)] = v.astype(float)

    run(tickers)
    missing = [t for t in tickers if t not in result]
    if missing:
        print(f"[prices] 取れなかった {len(missing)} 銘柄を取り直します: {missing}")
        time.sleep(5)
        run(missing)
    print(f"[prices] {len(result)}/{len(tickers)} 銘柄を取得")
    return result


# 市場カードの細かいチャート用。期間 → （取得期間, 足の長さ, 表示する営業日数）
INTRADAY = {"1": ("5d", "5m", 1), "5": ("1mo", "15m", 5), "20": ("3mo", "60m", 20)}


def download_intraday(tickers: list[str], until: str | None = None) -> dict[str, dict]:
    """日経平均と TOPIX ETF の分足。期間ごとに {"t": [時刻], 銘柄: [値]} を返す。取れなければ空。

    時刻は日本時間の "YYYY-MM-DDTHH:MM"。銘柄ごとに時刻がずれることがあるので、合わせて前の値で埋める。
    """
    out: dict[str, dict] = {}
    for h, (period, interval, days) in INTRADAY.items():
        try:
            raw = yf.download(tickers, period=period, interval=interval, auto_adjust=True,
                              group_by="column", threads=True, progress=False, prepost=False)
        except Exception as exc:  # noqa: BLE001
            print(f"[intraday] {interval} を取れませんでした: {exc}")
            continue
        if raw is None or raw.empty:
            continue
        if isinstance(raw.columns, pd.MultiIndex):
            lv0 = raw.columns.get_level_values(0)
            closes = raw["Close"] if "Close" in lv0 else raw.xs("Close", axis=1, level=1)
        else:
            closes = raw[["Close"]].rename(columns={"Close": tickers[0]})
        idx = pd.to_datetime(closes.index)
        idx = idx.tz_localize("UTC") if idx.tz is None else idx
        closes.index = idx.tz_convert("Asia/Tokyo")
        closes = closes.sort_index().ffill()
        if until:  # 日足の最新日（asof）までにそろえる。場中の途中の値は出さない
            closes = closes[[str(d) <= until for d in closes.index.date]]
        # 直近 days 営業日分だけ残す。先頭には前の日の最後の値を 1 本置き、そこを 0% の基準にする
        all_dates = sorted(set(closes.index.date))
        dates = all_dates[-days:]
        base = closes[closes.index.date == all_dates[-days - 1]].tail(1) if len(all_dates) > days else closes.iloc[:0]
        closes = pd.concat([base, closes[[d in dates for d in closes.index.date]]])
        closes = closes.dropna(how="all")
        if len(closes) < 3:
            continue
        block: dict = {"interval": interval, "t": [t.strftime("%Y-%m-%dT%H:%M") for t in closes.index]}
        for t in tickers:
            if t in closes.columns and closes[t].notna().any():
                block[t] = [None if pd.isna(v) else round(float(v), 2) for v in closes[t]]
        out[h] = block
        print(f"[intraday] {h} 日: {interval} × {len(closes)} 本")
    return out


def fill_closes_from_quotes(closes: dict[str, pd.Series], volumes: dict[str, pd.Series] | None,
                            before: pd.Timestamp | None) -> pd.Timestamp | None:
    """日足から直近の営業日の行が抜けているとき（Yahoo は早朝や週末に前日分が抜けることがある）、
    銘柄ごとの「確定した終値」（チャートの regularMarketPrice。大引け後の時刻のもの）で補う。
    分足の最後の値は大引けの値と食い違うので使わない。補った日を返す（補わなかったら None）。"""
    def quote(t: str) -> tuple[pd.Timestamp, float, float | None] | None:
        try:
            tk = yf.Ticker(t)
            tk.history(period="5d", interval="1d")
            m = tk.history_metadata or {}
            price, ts = m.get("regularMarketPrice"), m.get("regularMarketTime")
            if not price or not ts:
                return None
            at = pd.Timestamp(ts) if isinstance(ts, (pd.Timestamp, str)) else pd.Timestamp(int(ts), unit="s", tz="UTC")
            at = (at.tz_localize("UTC") if at.tz is None else at).tz_convert("Asia/Tokyo")
            vol = m.get("regularMarketVolume")
            return at, float(price), float(vol) if vol else None
        except Exception as exc:  # noqa: BLE001
            print(f"[prices] {t} の確定値を取れませんでした: {exc}")
            return None

    q = quote(N225)
    if q is None:
        return None
    at = q[0]
    day = pd.Timestamp(at.date())
    # 大引け（15:30）後の確定値だけ使う。場中の値や、まだ場中の今日の分は使わない
    if at.hour * 60 + at.minute < 15 * 60 + 25 or (before is not None and day >= before):
        return None
    if N225 in closes and closes[N225].index[-1] >= day:
        return None
    filled = 0
    for t, s in list(closes.items()):
        if s.index[-1] >= day:
            continue
        qt = q if t == N225 else quote(t)
        if qt is None:
            continue
        t_at, price, vol = qt
        if pd.Timestamp(t_at.date()) != day or t_at.hour * 60 + t_at.minute < 15 * 60 + 25:
            continue  # 売買がなかった銘柄など。その日は埋めない
        closes[t] = pd.concat([s, pd.Series({day: price})]).astype(float)
        if volumes is not None and vol and t in volumes and volumes[t].index[-1] < day:
            volumes[t] = pd.concat([volumes[t], pd.Series({day: vol})])
        filled += 1
    if not filled:
        return None
    print(f"[prices] 日足に {day:%m/%d} が無かったので、{filled} 銘柄を確定した終値で補いました")
    return day


def fill_recent_closes(ticker: str, s: pd.Series, before: pd.Timestamp | None) -> pd.Series:
    """日足の最新日が欠けているとき、5 分足の各日の最後の値で埋める（場中は Yahoo の日足から前日の行が抜けることがある）。
    before より前の日だけ使う（場中の途中の値は使わない）。"""
    try:
        raw = yf.download(ticker, period="5d", interval="5m", auto_adjust=True, progress=False, prepost=False)
    except Exception as exc:  # noqa: BLE001
        print(f"[prices] {ticker} の分足を取れませんでした: {exc}")
        return s
    if raw is None or raw.empty:
        return s
    c = raw["Close"]
    if isinstance(c, pd.DataFrame):
        c = c.iloc[:, 0]
    c = c.dropna()
    idx = pd.to_datetime(c.index)
    idx = idx.tz_localize("UTC") if idx.tz is None else idx
    c.index = idx.tz_convert("Asia/Tokyo")
    last_by_day = c.groupby(c.index.date).last()
    add = {}
    for d, v in last_by_day.items():
        day = pd.Timestamp(d)
        if day > s.index[-1] and (before is None or day < before):
            add[day] = float(v)
    if not add:
        return s
    print(f"[prices] {ticker} の日足に無い日を分足の最後の値で補いました: {', '.join(f'{k:%m/%d}' for k in add)}")
    return pd.concat([s, pd.Series(add)]).sort_index()
