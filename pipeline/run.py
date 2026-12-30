"""
毎日の計算の入口。

  python -m pipeline.run --out site/data

環境変数（すべて任意）:
  GEMINI_API_KEY      Gemini API のキー。ないときはニュースの見出しだけ集める
  GEMINI_MODEL        使うモデル（既定: gemini-3.5-flash-lite）
  NEWS_MAX_CALLS      1 回の実行で Gemini を呼ぶ回数の上限（市場概況 1＋銘柄。既定: 30）
  NEWS_MODE=reuse     Gemini を呼ばず、前回の判定を使い回す（push 時のビルド用）
  NEWS_FORCE=1        同じ日に確認済みでも Gemini を呼ぶ（手動の Run workflow）
  RUN_MODE            予約実行の種類。midday＝昼（前場の途中経過・Gemini はひとことだけ）、
                      close＝夕方（終値・Gemini なし）、news または空＝夜（ニュース確認とひとこと）
  PREV_URL            前回の latest.json の URL（判定の使い回しに使う）
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

from . import analysis, events, history, lab, live, news, picks, prices, track, watchlist

ORDER = {"buy": 0, "caution": 1, "rise": 2, "watch": 3, "none": 4}


NEWS_KEEP_DAYS = 14  # Gemini の「悪材料あり」で要注意にするのは、確認からこの日数まで


def load_prev(out: Path) -> dict:
    """公開中の前回の結果。Gemini の確認・見立て・前回の決算日はここにしかないので、
    通信の失敗で読めないまま空として進めると、全部消えたものを公開してしまう。読めなければ中止する。"""
    url = os.environ.get("PREV_URL", "").strip()
    if not url:
        f = out / "latest.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    why = ""
    for attempt in range(4):
        if attempt:
            time.sleep(10 * attempt)
        try:
            # 公開したばかりだと途中のキャッシュが古い結果を返すことがあるので、毎回違う URL で読む
            resp = requests.get(url, params={"t": int(time.time())}, timeout=30)
            if resp.status_code == 404:
                return {}  # まだ一度も公開していない
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError) as exc:
            why = str(exc)
            print(f"[prev] 前回の結果を読めませんでした（{attempt + 1} 回目）: {exc}")
    raise SystemExit(f"公開中の結果を読めないので中止します（公開中のものはそのまま残ります）: {why}")


def skip_run(why: str) -> None:
    """今回は公開しない。Actions は失敗（赤）にせず、公開中のものをそのまま残す。"""
    print(f"[skip] {why}")
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write("skip=true\n")


def benchmark(market: pd.Series, topix: pd.Series | None, notes: list[str]) -> tuple[pd.Series, str]:
    """地合いの物差し。TOPIX（1306 ETF）を日経平均の営業日にそろえて返す。取れないときだけ日経平均。"""
    if topix is not None and len(topix) >= 250:
        b = topix.reindex(market.index).ffill(limit=5)
        if pd.notna(b.iloc[-1]):
            if topix.index[-1] < market.index[-1]:
                print(f"[bench] TOPIX は {topix.index[-1]:%Y-%m-%d} まで。それより後は前の値で埋めます")
            return b, "topix"
    why = "取れなかった" if topix is None else (
        f"{len(topix)} 日分（{topix.index[0]:%Y-%m-%d}〜{topix.index[-1]:%Y-%m-%d}）しかなかった")
    notes.append(f"TOPIX（1306）が{why}ので、今回は日経平均を物差しにして判定しました")
    print(f"[bench] TOPIX が{why}ので日経平均を物差しにします")
    return market, "n225"


def news_order(st: dict, old: dict | None, prev_label: str | None) -> tuple:
    """Gemini に確認させる順番。1 晩に聞ける数より対象が多いので、
    毎晩確かめるのは買い候補と初動候補。残りはまだ確認していないもの・新しく要注意になったものを先に、
    あとは確認が古い順に回す（いつも同じ銘柄が後回しになり、何日も前の判定が残り続けるのを防ぐ）。"""
    label = st["signal"]["label"]
    z = st.get("z20") or 0
    if label == "buy":
        return (0, "", z)
    if label == "rise":
        return (1, "", z)
    checked = old.get("asof") or "" if old and old.get("by") == "gemini" and old.get("kind", "drop") == "drop" else ""
    if not checked or (label == "caution" and prev_label != "caution"):
        return (2, "", ORDER[label], z)
    return (3, checked, ORDER[label], z)


def attach_news(stocks: list[dict], prev: dict, asof: str, market_r20: float | None,
                g: news.Gemini | None) -> None:
    prev_news = {s["code"]: s.get("news") for s in prev.get("stocks", [])}
    prev_label = {s["code"]: s["signal"]["label"] for s in prev.get("stocks", [])}
    targets = [s for s in stocks if s["signal"]["label"] != "none"]
    targets.sort(key=lambda s: news_order(s, prev_news.get(s["code"]), prev_label.get(s["code"])))
    for st in targets:
        kind = "rise" if st["signal"]["label"] == "rise" else "drop"
        old = prev_news.get(st["code"])
        if (old and old.get("by") == "gemini" and old.get("asof") == asof
                and old.get("v") == news.NEWS_VERSION and old.get("kind", "drop") == kind):
            st["news"] = old
        else:
            judge = news.judge_rise if kind == "rise" else news.judge_stock
            st["news"] = judge(g, st, market_r20, asof) if g else None
            if st["news"] is None:
                # 前回の結果があればそれを使う（毎回 RSS を叩くと断られる）。無いときだけ見出しを取りに行く
                st["news"] = old if old and old.get("kind", "drop") == kind else news.headlines(st["name"])
        n = st.get("news")
        fresh = n and (pd.Timestamp(asof) - pd.Timestamp(n.get("asof") or "1970-01-01")).days <= NEWS_KEEP_DAYS
        if fresh and n.get("bad_news") is True and st["signal"]["label"] in ("buy", "watch"):
            st["signal"] = {
                "label": "caution",
                "reason": st["signal"]["reason"].split("。")[0] + "。Gemini が個別の悪材料を見つけた",
            }


def write_stock_intraday(out: Path, rows: list[dict], intra: dict, asof: str) -> None:
    """銘柄ごとの分足を data/intraday/<コード>.json に書く（詳細を開いたときだけ読む）。
    セクターは構成銘柄の「前の日の終値＝100」にそろえた平均。"""
    d = out / "intraday"
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("*.json"):
        f.unlink()
    if not intra:
        return
    members: dict[str, list[str]] = {}
    for r in rows:
        members.setdefault(r["sector"], []).append(r["code"] + ".T")

    def norm(v: list) -> list:
        base = next((x for x in v if x), None)
        return [None if (x is None or not base) else x / base * 100 for x in v]

    sector_avg: dict = {}
    for h, b in intra.items():
        for sec, ts in members.items():
            cols = [norm(b[t]) for t in ts if b.get(t)]
            avg = []
            for i in range(len(b["t"])):
                xs = [c[i] for c in cols if c[i] is not None]
                avg.append(round(sum(xs) / len(xs), 3) if xs else None)
            sector_avg[(h, sec)] = avg if cols else None
    n = 0
    for r in rows:
        t = r["code"] + ".T"
        blocks = {}
        for h, b in intra.items():
            if not b.get(t):
                continue
            blocks[h] = {"interval": b["interval"], "t": b["t"], "stock": b[t],
                         "sector": sector_avg.get((h, r["sector"])), "n225": b.get(prices.N225)}
        if blocks:
            (d / f"{r['code']}.json").write_text(
                json.dumps({"asof": asof, "h": blocks}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            n += 1
    print(f"[intraday] 銘柄ごとの分足 {n} 件を書きました")


# 長い履歴の始まり。保有タブの「売買だけの資産推移」で 1 年より前を描くため
HISTORY_START = "2024-01-04"
HISTORY_DAYS = 7   # 作ってからこの日数は、公開中のものをそのまま使い回す


def load_history(out: Path) -> dict | None:
    """公開中の history.json（PREV_URL の隣）。なければ None"""
    url = os.environ.get("PREV_URL", "").strip()
    try:
        if url:
            resp = requests.get(url.split("?")[0].replace("latest.json", "history.json"), timeout=60)
            return resp.json() if resp.ok else None
        f = out / "history.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    except Exception as exc:  # noqa: BLE001
        print(f"[long] 公開中のものを読めませんでした: {exc}")
        return None


def history_stale(h: dict | None, codes: list[str], asof: str, closes: dict[str, pd.Series]) -> str | None:
    """作り直しが要るなら理由を返す。使い回せるなら None"""
    if not h or not h.get("dates"):
        return "まだない"
    if (pd.Timestamp(asof) - pd.Timestamp(h["asof"])).days >= HISTORY_DAYS:
        return f"{HISTORY_DAYS} 日たった"
    if set(codes) - set(h.get("codes", [])):
        return "銘柄が増えた"
    last = pd.Timestamp(h["dates"][-1])
    for t, s in closes.items():
        old = (h["close"].get(t.removesuffix(".T")) or [None])[-1]
        if old and last in s.index and not 0.85 < float(s.loc[last]) / old < 1.18:
            return f"{t} が分割された"
    return None


def write_history(out: Path, rows: list[dict], asof: str, closes: dict[str, pd.Series]) -> str:
    """銘柄ごとの長い日足を data/history.json に書く（保有タブだけが読む）。配当は調整しない実際の値段。
    いまの銘柄リストに加えて、リストから外した銘柄（config/history_extra.csv）も入れる。
    取り直すのは週 1 回と、銘柄が増えた・分割があったときだけ。それ以外は公開中のものを使い回し、
    新しい日のぶんは画面が latest.json で補う。
    戻り値は中身の版（ハッシュ）。画面は版が変わったときだけ読み直す（圧縮しても 280KB ほどあるため）。"""
    codes = [r["code"] for r in rows]
    extra_csv = prices.ROOT / "config" / "history_extra.csv"
    if extra_csv.exists():
        for line in extra_csv.read_text(encoding="utf-8").splitlines()[1:]:
            c = line.split(",")[0].strip()
            if c and c not in codes:
                codes.append(c)
    h = load_history(out)
    why = history_stale(h, codes, asof, closes)
    if why:
        got = prices.download_closes([c + ".T" for c in codes], start=HISTORY_START, adjust=False)
        if got:
            df = pd.DataFrame(got).sort_index()
            df = df[df.index < pd.Timestamp(asof)]   # 当日は途中の値かもしれないので入れない
            df = df[df.notna().sum(axis=1) >= len(df.columns) * 0.3]   # 休日に紛れ込んだ行を除く
            h = {"asof": asof, "codes": codes, "dates": [f"{x:%Y-%m-%d}" for x in df.index],
                 "close": {str(t).removesuffix(".T"): [None if pd.isna(v) else round(float(v), 1) for v in df[t]]
                           for t in df.columns}}
    if not h:
        raise RuntimeError("長い履歴が取れませんでした")
    text = json.dumps(h, separators=(",", ":"))
    (out / "history.json").write_text(text, encoding="utf-8")
    print(f"[long] 長い履歴 {len(h['close'])} 銘柄・{len(h['dates'])} 日ぶん（{'取り直し: ' + why if why else '使い回し'}）")
    return hashlib.sha1(text.encode()).hexdigest()[:10]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site/data")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()

    prev = load_prev(out)
    rows, notes, source = watchlist.load()
    names = prices.load_names()
    for r in rows:
        if not r["name"]:
            r["name"] = names.get(r["code"], r["code"])

    tickers = [r["code"] + ".T" for r in rows] + [prices.N225, prices.TOPIX_ETF]
    volumes: dict = {}
    split_raw: dict[str, list] = {}
    gaps: dict = {}
    closes = prices.download_closes(tickers, volumes=volumes, splits=split_raw, gaps=gaps)
    if prices.N225 not in closes:
        raise SystemExit("日経平均が取れなかったので中止します")
    # 場中（大引け 15:30 の少し後まで）に動いたときは、今日の途中の値を「終値」として出さないように今日の分を外す
    now = pd.Timestamp.now(tz="Asia/Tokyo")
    today = pd.Timestamp(now.date())
    mode = os.environ.get("RUN_MODE", "").strip() or "news"
    if os.environ.get("NEWS_MODE") == "reuse" and now.hour * 60 + now.minute < 15 * 60 + 45:
        # 昼の回のあと、大引け前に push したときは、前場の途中経過のまま作り直す（前日の終値に戻さない）
        if prev.get("session") == "midday" and prev.get("asof") == now.strftime("%Y-%m-%d"):
            mode = "midday"
    # 昼の回は前場の途中の値をそのまま使う（画面では「前場・途中」と出す）。それ以外は場中なら今日の分を外す
    cut = None if mode == "midday" else (today if now.hour * 60 + now.minute < 15 * 60 + 45 else None)
    if cut is not None:
        closes = {t: s[s.index < cut] for t, s in closes.items()}
        volumes = {t: s[s.index < cut] for t, s in volumes.items()}
        print(f"[prices] 場中なので {today:%Y-%m-%d} の途中の値は使いません")
    # 直近の営業日の行が日足から抜けているときは、確定した終値で補う（早朝・週末に公開し直せるように）
    prices.fill_closes_from_quotes(closes, volumes, cut)
    market = closes.pop(prices.N225)
    topix = closes.pop(prices.TOPIX_ETF, None)

    # 日経平均の最新日が欠けることがある（Yahoo 側の都合）。銘柄のほうが新しい日まであれば取り直す
    latest = max((s.index[-1] for s in closes.values()), default=market.index[-1])
    if market.index[-1] < latest:
        print(f"[prices] 日経平均が {market.index[-1]:%Y-%m-%d} までしかないので取り直します（銘柄は {latest:%Y-%m-%d} まで）")
        again = prices.download_closes([prices.N225]).get(prices.N225)
        if again is not None and cut is not None:
            again = again[again.index < cut]
        if again is not None and again.index[-1] >= latest:
            market = again
        else:
            market = prices.fill_recent_closes(prices.N225, market, cut)
    if topix is not None and topix.index[-1] < market.index[-1]:
        topix = prices.fill_recent_closes(prices.TOPIX_ETF, topix, cut)
    # 地合いの物差し（要因分解・判定・成績の基準）は TOPIX（1306 ETF）。日経平均は半導体の値がさ株の比重が大きく、
    # 半導体が下げると日経も下げて「地合いにつられた下げ」に数えられてしまうため（2026-12 に日経平均から替えた）。
    # 営業日のそろえ方（カレンダー）と「データが古くないか」の確認は、これまでどおり日経平均で行う
    bench, bench_name = benchmark(market, topix, notes)
    prev_asof = prev.get("asof", "")
    # 公開中のものが場中に作られた（＝途中の値）なら、それより古くなっても上書きしてよい
    gen = str(prev.get("generated_at", ""))
    prev_partial = gen[:10] == prev_asof and gen[11:16] < "15:45"
    if prev_asof and not prev_partial and market.index[-1].strftime("%Y-%m-%d") < prev_asof:
        # 古いデータで新しい結果を上書きしない。Yahoo の日足は早朝などに前日分が抜けることがある
        skip_run(f"日経平均の最新日 {market.index[-1]:%Y-%m-%d} が公開中の {prev_asof} より古いので、今回は公開を見送ります")
        return
    # 祝日など今日の取引がない日は、定時の回（cron-job.org から）を見送る。Gemini も呼ばない。
    # 手動の Run workflow（force）と push（画面の更新）はそのまま進める
    scheduled = os.environ.get("NEWS_MODE", "") != "reuse" and not os.environ.get("NEWS_FORCE")
    if scheduled and market.index[-1] < today:
        skip_run(f"今日（{today:%Y-%m-%d}）は取引がない（休場）ので、今回は計算・公開を見送ります")
        return
    for r in rows:
        if r["code"] + ".T" not in closes:
            notes.append(f"{r['code']} {r['name']} の株価が取れませんでした（上場廃止・コード違いの可能性）")

    # 判定の成績表（過去 120 営業日に判定をやり直す）。成績タブを開いたときだけ読む。
    # 前の営業日の判定もここで分かるので、今日の判定の「入りと抜けの幅」に使う
    tr = None
    try:
        tr = track.backtest(rows, closes, bench, volumes)
    except Exception as exc:  # noqa: BLE001
        print(f"[track] 失敗: {exc}")
    prev_labels = (tr or {}).pop("prev_labels", None)
    res = analysis.analyze(rows, closes, bench, volumes, prev_labels=prev_labels)
    idx = market.index[-250:]
    asof = market.index[-1].strftime("%Y-%m-%d")
    n225 = analysis.market_block("日経平均", market, market.index)
    topix_block = analysis.market_block("TOPIX（1306 ETF）", topix, market.index) if topix is not None else None
    bench_r20 = (topix_block if bench_name == "topix" and topix_block else n225)["ret"]["20"]

    # 分足（1 日＝5 分足、5 日＝15 分足、20 日＝60 分足）。市場カードと銘柄詳細のチャート用。取れなくても続ける
    intraday: dict = {}
    intra_raw: dict = {}
    try:
        intra_raw = prices.download_intraday([r["code"] + ".T" for r in rows] + [prices.N225, prices.TOPIX_ETF], until=asof)
        for h, b in intra_raw.items():
            intraday[h] = {"interval": b["interval"], "t": b["t"],
                           "n225": b.get(prices.N225), "topix": b.get(prices.TOPIX_ETF)}
    except Exception as exc:  # noqa: BLE001
        print(f"[intraday] 失敗: {exc}")

    session = "midday" if mode == "midday" and asof == today.strftime("%Y-%m-%d") else "close"
    g = news.Gemini.from_env()
    if mode == "close":
        g = None  # 夕方は終値の計算だけ。ニュースは夜の回で（大引け後の発表が出そろってから）
    # 夜の予備の回: 同じ日の Gemini 確認がもう済んでいれば呼ばない（手動の Run workflow は NEWS_FORCE=1 で呼ぶ）
    if g and mode == "news" and prev.get("news_asof") == asof and not os.environ.get("NEWS_FORCE"):
        print(f"[news] {asof} の Gemini 確認は済んでいるので、今回は呼びません")
        g = None
    print(f"[mode] {mode}（{'前場の途中経過' if session == 'midday' else '終値'}）")

    # 市場概況を先に作る（銘柄の確認で呼び出し上限を使い切らないように）
    comment = prev.get("market_comment")
    # 同じ日の同じ時間帯（前場／終値）のひとことがあれば使う。夜の回は前場のひとことを書き直す
    fresh = comment and comment.get("asof") == asof and comment.get("session", "close") == session
    if mode == "close" and comment and comment.get("asof") == asof:
        fresh = True  # 夕方は昼のひとことを夜まで残す
    if not fresh:
        comment = None
        if g:
            secs = sorted(
                (s for s in res["sectors"] if s["dec"]["1"]),
                key=lambda s: s["dec"]["1"]["r"],
            )
            movers = "、".join(
                f"{s['name']} {s['dec']['1']['r'] * 100:+.1f}%" for s in (secs[:2] + secs[-2:])
            )
            comment = news.market_comment(g, asof, n225["ret"]["1"], movers, midday=session == "midday")


    # 銘柄ごとのニュース確認は夜の回だけ（昼・夕方は前回の結果を使う）
    attach_news(res["stocks"], prev, asof, bench_r20, g if mode == "news" else None)

    # Gemini の見立て（買い候補の上位 10 を 1 つずつ＋上位 3 を選ぶ）。夜の回だけ
    pk = prev.get("picks")
    if mode == "news":
        try:
            pk = picks.run(res["stocks"], bench_r20, asof, pk)
        except Exception as exc:  # noqa: BLE001
            print(f"[picks] 失敗: {exc}")

    # 決算発表予定日と大きな予定（取れなくても続ける）
    try:
        earn = events.earnings(rows, prev.get("stocks", []), now.date())
        schedule = events.build(rows, earn, now.date())
    except Exception as exc:  # noqa: BLE001
        print(f"[events] 失敗: {exc}")
        earn, schedule = {s["code"]: s.get("earnings") for s in prev.get("stocks", [])}, prev.get("events", [])
    for st in res["stocks"]:
        st["earnings"] = earn.get(st["code"]) or None

    # ついでに「今の判定がいつから続いているか」を各銘柄に付ける（成績表は先に計算してある）
    since = (tr or {}).pop("since", {}) if tr else {}
    past = history.PATH.read_text(encoding="utf-8") if history.PATH.exists() else ""
    days = [f"{x:%Y-%m-%d}" for x in idx]
    for st in res["stocks"]:
        x = since.get(st["code"])
        if st["signal"]["label"] == "caution":
            # Gemini の悪材料で要注意に変わった日は、やり直し計算には出てこない。毎晩の履歴からも数えて、長いほうにする
            y = history.streak(past, st["code"], "caution", asof, days)
            if y and (not x or x["label"] != "caution" or y["days"] > x["days"]):
                x = y
        if x and x["label"] == st["signal"]["label"]:
            st["signal"]["since"] = x["date"]
            st["signal"]["days"] = x["days"]
            if x["capped"]:
                st["signal"]["capped"] = True

    try:
        history_v = write_history(out, rows, asof, closes)
    except Exception as exc:  # noqa: BLE001 — なくても画面は 1 年ぶんで動く
        print(f"[long] 失敗: {exc}")
        history_v = None
    codes = {r["code"] for r in rows}
    splits = prices.merge_splits(prev.get("splits") or {},
                                 {t: x for t, x in split_raw.items() if t.removesuffix(".T") in codes},
                                 f"{market.index[0]:%Y-%m-%d}")
    print(f"[splits] 株式分割のあった銘柄 {len(splits)}: {splits}")

    repo = os.environ.get("GITHUB_REPOSITORY", "")
    result = {
        "generated_at": datetime.now(news.JST).strftime("%Y-%m-%dT%H:%M+09:00"),
        "asof": asof,
        "dates": [d.strftime("%Y-%m-%d") for d in idx],
        # bench＝要因分解・判定の物差し（topix。取れなかった日だけ n225）
        "market": {"n225": n225, "topix": topix_block, "intraday": intraday, "bench": bench_name,
                   "phase": analysis.market_phase(market)},
        "sectors": res["sectors"],
        "stocks": res["stocks"],
        "events": schedule,
        # 株式分割 {コード: [[日付, 倍率]]}。画面が、分割前の売買の記録を今の株数・単価に直すのに使う
        "splits": splits,
        # history.json の版。変わったときだけ画面が読み直す
        "history_v": history_v,
        # Gemini で確認した日。予備の予約実行で二重に呼ばないための印
        "news_asof": asof if (g and g.used and mode == "news") else prev.get("news_asof"),
        # 前場の途中経過（midday）か、終値（close）か
        "session": session,
        "market_comment": comment,
        "picks": pk,
        "watchlist": {
            "source": source,
            # 画面の「GitHub で開く」ボタン用
            "edit_url": f"https://github.com/{repo}/blob/main/config/watchlist.csv" if repo else None,
            "notes": notes,
        },
        "run": {
            "workflow_url": f"https://github.com/{repo}/actions/workflows/update.yml" if repo else None,
            "gemini_calls": g.used if g else 0,
            "gemini_tokens": [g.tokens_in, g.tokens_out] if g else [0, 0],
            "gemini_errors": (g.errors[:3] if g else []),
            "elapsed_sec": round(time.time() - started, 1),
        },
    }
    # 夜の判定を履歴に残す（Actions がリポジトリの history/signals.csv にコミットする）。SAVE_HISTORY=1 のときだけ
    if os.environ.get("SAVE_HISTORY") == "1" and mode == "news":
        try:
            history.save(history.rows(asof, res["stocks"], pk, bench_name))
        except Exception as exc:  # noqa: BLE001
            print(f"[history] 失敗: {exc}")
        try:
            lab.save(asof, res["stocks"], f"{idx[-2]:%Y-%m-%d}")
        except Exception as exc:  # noqa: BLE001
            print(f"[lab] 記録に失敗: {exc}")
    try:
        ltext = lab.PATH.read_text(encoding="utf-8") if lab.PATH.exists() else ""
        # 前場の途中の値では成績を付けない
        lm = bench[bench.index < market.index[-1]] if session == "midday" else bench
        lc, lg = closes, gaps
        first, used = lab.span(ltext)
        if first and first < f"{lm.index[0]:%Y-%m-%d}":
            # 記録が手元の 2 年ぶんより古くなったら、最初の記録の日から取り直す
            lg = {}
            lc = prices.download_closes(sorted({*closes, *(c + ".T" for c in used), prices.TOPIX_ETF}), start=first, gaps=lg)
            longer = lc.pop(prices.TOPIX_ETF, None)
            if longer is not None:
                lm = longer[longer.index <= lm.index[-1]]
        else:
            gone = [c + ".T" for c in sorted(used) if c + ".T" not in closes]  # リストから外した銘柄
            if gone:
                lc = {**closes, **prices.download_closes(gone, gaps=lg)}
        lo = lab.outcomes(ltext, lc, lg, lm, prices.TOPIX_ETF, [r["code"] for r in rows])
        (out / "lab.json").write_text(json.dumps(lo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"[lab] 記録した本命 {len(lo['signals'])} / 急落 {len(lo['events'])} 回")
    except Exception as exc:  # noqa: BLE001
        print(f"[lab] 失敗: {exc}")
    (out / "latest.json").write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    write_stock_intraday(out, rows, intra_raw, asof)
    if tr:
        # 本物の記録の成績。リストから外した銘柄の株価は、ここで足りない分だけ取る
        try:
            gone = [c + ".T" for c in sorted(live.codes(past)) if c + ".T" not in closes]
            every = {**closes, **(prices.download_closes(gone) if gone else {})}
            tr["live"] = live.outcomes(past, every, bench, [r["code"] for r in rows])
            if tr["live"]:
                print(f"[live] 本物の記録 {tr['live']['days']} 日ぶん / 新しく出した回数 {tr['live']['issued']}")
        except Exception as exc:  # noqa: BLE001
            print(f"[live] 失敗: {exc}")
        (out / "track.json").write_text(json.dumps(tr, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out / "codes.json").write_text(json.dumps(sorted([c, n] for c, n in names.items()), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    count = {k: sum(1 for s in res["stocks"] if s["signal"]["label"] == k) for k in ORDER}
    print(f"[done] {asof} の{'前場（途中）' if session == 'midday' else '終値'} / {len(res['stocks'])} 銘柄・{len(res['sectors'])} セクター / "
          f"買い候補 {count['buy']}・要注意 {count['caution']}・初動 {count['rise']}・様子見 {count['watch']} / "
          f"Gemini {result['run']['gemini_calls']} 回 / {result['run']['elapsed_sec']} 秒")
    for n in notes:
        print(f"[note] {n}")


if __name__ == "__main__":
    main()
