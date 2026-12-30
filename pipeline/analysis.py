"""
要因分解と判定。考え方は docs/DESIGN.md の「6. 要因分解の計算」を参照。

  市場要因     M = β_i × R_TOPIX
  セクター要因 S = R_セクター(i を除いた中央値) − β_セクター × R_TOPIX
  個別要因     I = R_i − M − S
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

# ---------------------------------------------------------------- 調整用の値
HORIZONS = (1, 5, 20, 60)   # 見る期間（営業日）
MAIN_H = 20                 # 判定に使う期間。数週間〜数ヶ月の保有を想定
BETA_WINDOW = 250           # β を求める日数（約 1 年）
BETA_MIN_DAYS = 60          # これより短いと β=1 とみなす

DROP_R20 = -0.06            # 20 日でこれ以下なら「下げている」
DROP_DD60 = -0.10           # 60 日高値からこれ以下でも「下げている」
COMMON_MAX = -0.03          # 買い候補: 市場＋セクター要因がこれ以下（つられて下げた）
IND_FLOOR_FOR_BUY = -0.04   # 買い候補: 個別要因がこれより浅い
IND_CAUTION = -0.05         # 要注意: 個別要因がこれ以下で、市場＋セクター要因より大きい
WATCH_R5 = -0.04            # 様子見: 5 日でこれ以下
# 入りと抜けに幅を持たせる（前の日に買い候補・要注意だった銘柄は、少し戻っただけでは外さない）。
# しきい値の境目で毎日入れ替わり、同じ銘柄が何度も「新しく」出ていたため（2026-12）
# 120 日のやり直しで、幅を広げる（−4%/−2%）ほど 5 日後の成績が少し落ちたので、狭めの幅にした
BUY_EXIT_R20 = -0.05        # 買い候補を続ける: 20 日の下げがこれ以下のあいだ（入るのは DROP_R20 = −6%）
BUY_EXIT_COMMON = -0.03     # 買い候補を続ける: 市場＋セクター要因がこれ以下のあいだ（入るのと同じ）
CAUTION_EXIT = -0.045       # 要注意を続ける: 個別要因がこれ以下のあいだ（入るのは IND_CAUTION = −5%）
# 厳選（1〜2 週間で手放す前提の 10 日向け）。買い候補のうち、深く下げて直近 5 日もまだ下げているもの。
# 約 4 年（2022-12〜2026-12）のやり直しで 10 日後 TOPIX 比 +1.19%・勝率 56%（買い候補全体は +0.18%）
STRICT_R20 = -0.10          # 厳選: 20 日の下げがこれ以下
HONMEI_M20 = -0.03          # 検証ページの本命: 厳選のうち、市場の分がこれ以下（2026-12-31 に固定。動かさない）
STRICT_R5 = -0.03           # 厳選: 直近 5 日の下げがこれ以下（まだ下げている）

# 相場の段階（日経平均の 1 年高値からの下げ）。1965〜2026 年の検証は docs/DESIGN.md の「相場の段階」を参照
PHASE_WATCH = -0.10         # 警戒: ここで買っても、いつ買っても同じくらいの成績だった
PHASE_SHOCK = -0.15         # ショック: ここから分けて買うと、1 年後の勝率が高かった
PHASE_DEEP = -0.25          # 深い下げ: 長い下げ相場の入り口のことがあり、成績が落ちた
PHASE_END = -0.03           # 高値からここまで戻ったら、その回の下げは終わり
PHASE_BACK = 0.05           # いちばん深いところからこれ以上戻ったら「戻り途中」

# 初動候補（上がり始め）。docs/DESIGN.md の「7. 初動候補」を参照
RISE_NEAR_HIGH = -0.03      # 必須: 60 日高値からこれ以内（高値圏）
RISE_MAX_EXT = 0.15         # 必須: 50 日線からの上離れがこれ以下（上がりすぎていない）
RISE_MAX_R60 = 0.50         # 必須: 60 日でこれ以上は「もう走った後」とみなす
RISE_BREAK_DAYS = 3         # 加点: 直近この日数のうちに 60 日高値を更新
RISE_SQUEEZE_PCTL = 0.25    # 加点: 直近 10 日のバンド幅の最小が、過去 120 日の下位 25% 以内
RISE_VOL_RATIO = 1.5        # 加点: 直近 3 日の出来高が 50 日平均のこの倍以上
# 判定: 「60 日高値を更新」と「直前に値幅が収縮」の両方（VCP に近い形）。出来高・TOPIX比・セクターは参考として表示。
# 公開中の 60 銘柄・直近約 100 営業日で試したところ、5 条件のうち 3 つ以上、のような数で決めるより
# この 2 つの組み合わせのほうが、その後の日経比が良かった（10 日後の中央値 +1.3%、全体は +0.6%）。


def _f(x: float | None, nd: int = 4) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), nd)


def align(closes: dict[str, pd.Series], market: pd.Series) -> pd.DataFrame:
    """物差し（TOPIX）の営業日（＝日経平均の営業日）に揃える。売買のなかった日は前日の終値で埋める（最大 5 日）。"""
    idx = market.index
    return pd.DataFrame({t: s.reindex(idx).ffill(limit=5) for t, s in closes.items()}, index=idx)


def period_return(s: pd.Series, h: int) -> float | None:
    if len(s) <= h:
        return None
    a, b = s.iloc[-1 - h], s.iloc[-1]
    if pd.isna(a) or pd.isna(b) or a <= 0:
        return None
    return float(b / a - 1)


def compound(daily: pd.Series, h: int) -> float | None:
    tail = daily.iloc[-h:]
    if tail.isna().all():
        return None
    return float((1 + tail.fillna(0)).prod() - 1)


def beta(y: np.ndarray | pd.Series, x: np.ndarray | pd.Series) -> float:
    """x（物差し）が 1 動いたとき y が何動くか。y と x は同じ営業日にそろえてあること。"""
    y, x = np.asarray(y, dtype=float)[-BETA_WINDOW:], np.asarray(x, dtype=float)[-BETA_WINDOW:]
    ok = ~(np.isnan(y) | np.isnan(x))
    if ok.sum() < BETA_MIN_DAYS:
        return 1.0
    y, x = y[ok], x[ok]
    dx = x - x.mean()
    vx = float(dx @ dx)
    if vx <= 0:
        return 1.0
    return float(np.clip(float(dx @ (y - y.mean())) / vx, 0.0, 3.0))


def decompose(r: float | None, rm: float | None, b: float,
              rsx: float | None, bsx: float) -> dict | None:
    """騰落率 r を 市場 m・セクター s・個別 i に分ける。3 つを足すと r に戻る。"""
    if r is None or rm is None:
        return None
    m = b * rm
    s = (rsx - bsx * rm) if rsx is not None else 0.0
    return {"r": _f(r), "m": _f(m), "s": _f(s), "i": _f(r - m - s)}


def pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:+.1f}%"


def classify(d20: dict | None, d5: dict | None, dd60: float | None,
             prev: str | None = None) -> tuple[str, str]:
    """戻り値は（判定, 理由）。判定は buy / caution / watch / none（初動候補 rise は analyze で別に付ける）。
    prev は前の営業日の判定。買い候補・要注意は、入るより緩い条件で続ける（入りと抜けに幅）。"""
    label, reason = _classify(d20, d5, dd60)
    if not d20 or prev not in ("buy", "caution") or label == prev:
        return label, reason
    r, m, s, i = d20["r"], d20["m"], d20["s"], d20["i"]
    head = f"20 日で {pct(r)}（TOPIX {pct(m)}・セクター {pct(s)}・個別 {pct(i)}）"
    if prev == "caution" and label != "buy" and i <= CAUTION_EXIT and i < m + s:
        return "caution", f"{head}。下げの主因は個別要因（個別が {pct(CAUTION_EXIT)} より戻るまで続ける）"
    if prev == "buy" and label in ("watch", "none") and r <= BUY_EXIT_R20 and m + s <= BUY_EXIT_COMMON \
            and i > IND_FLOOR_FOR_BUY:
        return "buy", f"{head}。下げの大半は地合いとセクターにつられたもの（{pct(BUY_EXIT_R20)} より戻るまで続ける）"
    return label, reason


def is_strict(label: str, d20: dict | None, d5: dict | None) -> bool:
    """厳選: 買い候補のうち、20 日で −10% 以下かつ直近 5 日もまだ −3% 以下"""
    return (label == "buy" and d20 is not None and d5 is not None
            and d20["r"] <= STRICT_R20 and d5["r"] <= STRICT_R5)


def _classify(d20: dict | None, d5: dict | None, dd60: float | None) -> tuple[str, str]:
    if not d20:
        return "none", ""
    r, m, s, i = d20["r"], d20["m"], d20["s"], d20["i"]
    common = m + s
    dropping = r <= DROP_R20                                  # 20 日で実際に下げている
    deep = dd60 is not None and dd60 <= DROP_DD60             # 60 日高値から大きく下にいる
    if not dropping and not deep:
        if d5 and d5["r"] <= WATCH_R5:
            return "watch", f"直近 5 日で {pct(d5['r'])}。20 日で見るとまだ大きな下げではない"
        return "none", ""
    head = f"20 日で {pct(r)}（TOPIX {pct(m)}・セクター {pct(s)}・個別 {pct(i)}）"
    if i <= IND_CAUTION and i < common:
        return "caution", f"{head}。下げの主因は個別要因"
    if dropping and common <= COMMON_MAX and i > IND_FLOOR_FOR_BUY:
        return "buy", f"{head}。下げの大半は地合いとセクターにつられたもの"
    if not dropping:
        return "watch", f"60 日高値から {pct(dd60)}。直近 20 日は {pct(r)} で、下げは落ち着きつつある"
    return "watch", f"{head}。主因がはっきりしない"


def rise_check(s: pd.Series, vol: pd.Series | None, rel20: float | None,
               sector_rel20: float | None) -> dict | None:
    """上がり始め（初動）の条件を調べる。必須条件を満たさなければ None。

    s: 終値（日経平均の営業日にそろえたもの）、vol: 出来高（なければ None）
    rel20: 20 日の騰落率 − TOPIX、sector_rel20: セクター平均の 20 日 − TOPIX
    """
    v = s.dropna()
    if len(v) < 130:
        return None
    last = float(v.iloc[-1])
    hi60 = float(v.iloc[-60:].max())
    ma50 = float(v.iloc[-50:].mean())
    ma200 = float(v.iloc[-200:].mean()) if len(v) >= 200 else None
    r60 = last / float(v.iloc[-61]) - 1 if len(v) > 60 else None
    near = last / hi60 - 1
    ext = last / ma50 - 1
    # 必須: 高値圏・上昇トレンド・まだ走りすぎていない
    if near < RISE_NEAR_HIGH or last <= ma50 or (ma200 is not None and ma50 <= ma200):
        return None
    if ext > RISE_MAX_EXT or (r60 is not None and r60 > RISE_MAX_R60):
        return None

    hits: list[str] = []
    # 1. 60 日高値の更新（直近数日のうち、その日までの 60 日の最高値を超えた日がある）
    prev_hi = v.shift(1).rolling(60).max()
    if (v.iloc[-RISE_BREAK_DAYS:] > prev_hi.iloc[-RISE_BREAK_DAYS:]).any():
        hits.append("60日高値を更新")
    # 2. 値幅の収縮（ボリンジャーバンド幅が過去 120 日の中で狭かった）
    ma20 = v.rolling(20).mean()
    bw = (4 * v.rolling(20).std() / ma20).dropna().iloc[-120:]
    if len(bw) >= 60 and float(bw.iloc[-11:-1].min()) <= float(bw.quantile(RISE_SQUEEZE_PCTL)):
        hits.append("直前に値幅が収縮")
    # 3. 出来高の急増
    vr = None
    if vol is not None:
        vv = vol.reindex(v.index).dropna()
        vv = vv[vv > 0]
        if len(vv) >= 53:
            base = float(vv.iloc[-53:-3].mean())
            vr = float(vv.iloc[-3:].mean()) / base if base > 0 else None
            if vr is not None and vr >= RISE_VOL_RATIO:
                hits.append(f"出来高 {vr:.1f} 倍")
    # 4. 市場（TOPIX）より強い
    if rel20 is not None and rel20 > 0:
        hits.append("TOPIXより強い")
    # 5. セクターも強い
    if sector_rel20 is not None and sector_rel20 > 0:
        hits.append("セクターも強い")
    return {"score": len(hits), "hits": hits, "near_high": _f(near), "ext50": _f(ext), "vol_ratio": _f(vr, 2)}


class Panel:
    """全銘柄の終値を物差しの営業日にそろえた表と、日ごとの騰落率。
    成績のやり直しは同じ表を 1 日ずつ短く切って使う（毎日そろえ直すと、その分だけ時間がかかるため）。
    そろえ方も騰落率も過去の値だけで決まるので、あとから切っても「その日までの株価で計算した」のと同じになる。"""

    def __init__(self, px: pd.DataFrame, rets: pd.DataFrame, market: pd.Series, mret: pd.Series):
        self.px, self.rets, self.market, self.mret = px, rets, market, mret

    @classmethod
    def build(cls, watch: list[dict], closes: dict[str, pd.Series], market: pd.Series) -> "Panel":
        tickers = [w["code"] + ".T" for w in watch if w["code"] + ".T" in closes]
        px = align({t: closes[t] for t in tickers}, market)
        return cls(px, px.pct_change(fill_method=None), market, market.pct_change(fill_method=None))

    def upto(self, n: int) -> "Panel":
        """始めから n 営業日ぶん"""
        return Panel(self.px.iloc[:n], self.rets.iloc[:n], self.market.iloc[:n], self.mret.iloc[:n])


def analyze(watch: list[dict], closes: dict[str, pd.Series] | None, market: pd.Series | None,
            volumes: dict[str, pd.Series] | None = None, prev_labels: dict[str, str] | None = None,
            panel: Panel | None = None, light: bool = False) -> dict:
    """銘柄ごと・セクターごとの指標を計算する。prev_labels は前の営業日の判定（コード → 判定。入りと抜けの幅に使う）。
    panel を渡すと closes と market の代わりにそれを使う。
    light=True は判定だけが要るとき（成績のやり直し）。チャート用の値の並びとセクターの集計を省く。"""
    panel = panel or Panel.build(watch, closes or {}, market)
    market, mret = panel.market, panel.mret
    # 株価がまだ 1 日もない銘柄（上場したばかり。成績のやり直しで上場前の日を計算するとき）は外す
    has = panel.px.notna().any()
    px = panel.px if has.all() else panel.px.loc[:, has]
    rets = panel.rets if has.all() else panel.rets.loc[:, has]

    sectors: dict[str, list[str]] = {}
    for w in watch:
        if w["code"] + ".T" in px.columns:
            sectors.setdefault(w["sector"], []).append(w["code"] + ".T")

    pv, rv, mv = px.to_numpy(dtype=float), rets.to_numpy(dtype=float), mret.to_numpy(dtype=float)
    col = {t: j for j, t in enumerate(px.columns)}
    betas = {t: beta(rv[:, j], mv) for t, j in col.items()}
    rm = {h: period_return(market, h) for h in HORIZONS}
    rm20 = rm[20]
    # セクター平均の 20 日（TOPIX との差）。初動の「セクターも強い」に使う
    sector_rel: dict[str, float | None] = {}
    for name, members in sectors.items():
        r = compound(rets[members].mean(axis=1, skipna=True), 20)
        sector_rel[name] = None if r is None or rm20 is None else r - rm20
    pr: dict[tuple[str, int], float | None] = {}
    for h in HORIZONS:
        a, b = (pv[-1 - h], pv[-1]) if len(pv) > h else (np.full(len(col), np.nan),) * 2
        for t, j in col.items():
            pr[(t, h)] = float(b[j] / a[j] - 1) if a[j] > 0 and not np.isnan(b[j]) else None

    stocks: list[dict] = []
    for w in watch:
        t = w["code"] + ".T"
        if t not in px.columns:
            continue
        v = pv[:, col[t]]
        # セクターの基準は「自分以外の銘柄の中央値」。平均だと、1 銘柄の急落が
        # ほかの銘柄のセクター要因に混ざってしまう（個別の悪材料が見えにくくなる）
        others = [o for o in sectors[w["sector"]] if o != t]
        b = betas[t]
        bsx = float(np.median([betas[o] for o in others])) if others else 1.0
        dec = {}
        for h in HORIZONS:
            r = pr[(t, h)]
            vals = [pr[(o, h)] for o in others if pr[(o, h)] is not None]
            rsx = float(np.median(vals)) if vals else None
            dec[str(h)] = decompose(r, rm[h], b, rsx, bsx)

        ok = ~np.isnan(v)
        valid = v[ok]
        last = float(valid[-1])
        hi60 = float(valid[-60:].max())
        y1 = valid[-250:]
        dd60 = last / hi60 - 1 if hi60 > 0 else None
        span = float(y1.max() - y1.min())
        pos1y = (last - float(y1.min())) / span if span > 0 else None
        rr = rv[-60:, col[t]]
        rr = rr[~np.isnan(rr)]
        vol = float(rr.std(ddof=1)) if len(rr) > 1 else None
        r20 = dec["20"]["r"] if dec["20"] else None
        z20 = r20 / (vol * math.sqrt(20)) if (r20 is not None and vol and vol > 0) else None
        label, reason = classify(dec["20"], dec["5"], dd60, (prev_labels or {}).get(w["code"]))
        strict = is_strict(label, dec["20"], dec["5"])
        if strict:
            reason += f"。厳選（20 日 {pct(STRICT_R20)} 以下で、直近 5 日もまだ {pct(dec['5']['r'])}）"
        rise = None
        if label == "none":
            rel20 = None if r20 is None or rm20 is None else r20 - rm20
            rise = rise_check(px[t], (volumes or {}).get(t), rel20, sector_rel.get(w["sector"]))
            if rise and {"60日高値を更新", "直前に値幅が収縮"} <= set(rise["hits"]):
                label = "rise"
                reason = "もみ合いで値幅が縮んだあと、60 日高値を抜けた。" + "・".join(rise["hits"][2:] or ["ほかの条件は該当なし"])
            else:
                rise = None
        stocks.append({
            "code": w["code"], "name": w["name"], "sector": w["sector"], "memo": w["memo"],
            "last": _f(last, 2), "asof": px.index[np.flatnonzero(ok)[-1]].strftime("%Y-%m-%d"),
            "dec": dec, "beta": _f(b, 2), "dd60": _f(dd60), "pos1y": _f(pos1y, 3), "z20": _f(z20, 2),
            "signal": {"label": label, "reason": reason, **({"strict": True} if strict else {}),
                       **({"honmei": True} if strict and dec["20"]["m"] <= HONMEI_M20 else {})},
            "rise": rise,
            "series": [] if light else [_f(x, 2) for x in v[-250:]],
        })
    if light:
        return {"stocks": stocks, "sectors": []}

    sector_out: list[dict] = []
    for name, members in sectors.items():
        sr = rets[members].mean(axis=1, skipna=True)
        b = beta(sr, mret)
        dec = {}
        for h in HORIZONS:
            r = compound(sr, h)
            m = rm[h]
            dec[str(h)] = None if r is None or m is None else {"r": _f(r), "m": _f(b * m), "s": _f(r - b * m)}
        level = (1 + sr.iloc[-250:].fillna(0)).cumprod()
        sector_out.append({
            "name": name, "beta": _f(b, 2), "dec": dec,
            "codes": [m.removesuffix(".T") for m in members],
            "series": [_f(v * 100, 2) for v in level],
        })

    return {"stocks": stocks, "sectors": sector_out}


def market_phase(s: pd.Series) -> dict | None:
    """指数が 1 年高値からどれだけ下げているかと、相場の段階。

    key: calm 平時 / watch 警戒 / shock ショック / deep 深い下げ / back 戻り途中（この回の底の深さで決める）
    low はこの回の下げでいちばん深かったところ。検証で良かったのは「初めて届いたとき」なので、
    底からもう戻っている途中は、同じ下げ幅でも買い始めの合図にしない。"""
    s = s.dropna()
    d = (s / s.rolling(250, min_periods=60).max() - 1).dropna()
    if d.empty:
        return None
    now, low, back = float(d.iloc[-1]), 0.0, False
    for x in d.to_numpy():
        if x > PHASE_END:
            low, back = float(x), False      # 高値の近くまで戻った。次の下げは新しい回
        elif x < low:
            low, back = float(x), False      # 底を更新
        elif x - low >= PHASE_BACK:
            back = True                      # 一度戻り始めたら、底を更新するまで「戻り途中」（境目で毎日入れ替わらないように）
    if low > PHASE_WATCH:
        key = "calm"
    elif back:
        key = "back"
    else:
        key = "deep" if low <= PHASE_DEEP else "shock" if low <= PHASE_SHOCK else "watch"
    return {"key": key, "dd": _f(now), "low": _f(low)}


def market_block(name: str, s: pd.Series, idx: pd.Index) -> dict:
    s = s.reindex(idx).ffill(limit=5)
    return {
        "name": name,
        "last": _f(s.dropna().iloc[-1], 2) if s.notna().any() else None,
        "ret": {str(h): _f(period_return(s, h)) for h in HORIZONS},
        "series": [_f(v, 2) for v in s.iloc[-250:]],
    }
