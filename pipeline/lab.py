"""検証ページ「本命」。条件を固定して、出た日からの成績を記録する。

- 条件は analysis.is_strict（20 日 −10%・5 日 −3%）と HONMEI_M20（市場の分 −3%）。v1 は 2026-12-31 に固定。成績を見て動かすと検証にならないので、変えるときは RULE の番号を上げて別の記録にする
- 記録は夜の回だけ（history/lab.csv）。Gemini の悪材料で要注意に変わった銘柄は入らない
- 買ったことにするのは翌営業日の寄り付き。比べる相手は、同じ日に同じ買い方をした 監視銘柄の平均 と TOPIX（1306 ETF）
- つよしくんが選んだ・見送ったの記録は端末の中だけ（ここには入れない。リポジトリは誰でも見られるため）
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

import numpy as np
import pandas as pd

from . import analysis

RULE = "v1"
HORIZONS = (10, 20, 60)
GAP = 20               # 本命がこの営業日数より長く出なければ、次は別の急落と数える
PLAN = (0, 5, 10)      # 3 回に分けて買う日（急落で最初に出た日から何営業日後か）
PLAN_HOLD = 20
PATH = Path(__file__).resolve().parent.parent / "history" / "lab.csv"
COLUMNS = ["rule", "date", "code", "name", "sector", "new", "last", "r20", "r5", "m20", "i20", "news_checked"]


def rows(asof: str, stocks: list[dict], before: str | None, text: str) -> list[dict]:
    """その晩の本命を記録の行にする。before は前の営業日（そこで本命でなければ「新しく出た」）"""
    had = {r["code"] for r in csv.DictReader(io.StringIO(text)) if r["date"] == before and r["rule"] == RULE} if text.strip() else set()
    f = lambda x: "" if x is None else f"{x:.4f}"  # noqa: E731
    out = []
    for s in stocks:
        if not s["signal"].get("honmei"):
            continue
        n = s.get("news") or {}
        out.append({
            "rule": RULE, "date": asof, "code": s["code"], "name": s["name"], "sector": s["sector"],
            "new": "" if s["code"] in had else "1", "last": s["last"],
            "r20": f(s["dec"]["20"]["r"]), "r5": f(s["dec"]["5"]["r"]), "m20": f(s["dec"]["20"]["m"]), "i20": f(s["dec"]["20"]["i"]),
            "news_checked": "1" if n.get("by") == "gemini" and n.get("asof") == asof else "",
        })
    return out


def merge(text: str, asof: str, new: list[dict]) -> str:
    """同じ日の行は入れ替える（手動でもう一度動かしたとき）"""
    keep = [r for r in csv.DictReader(io.StringIO(text)) if not (r["date"] == asof and r["rule"] == RULE)] if text.strip() else []
    buf = io.StringIO()
    w = csv.DictWriter(buf, COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(sorted(keep + new, key=lambda r: (r["date"], r["rule"], str(r["code"]))))
    return buf.getvalue()


def save(asof: str, stocks: list[dict], before: str | None) -> None:
    text = PATH.read_text(encoding="utf-8") if PATH.exists() else ""
    new = rows(asof, stocks, before, text)
    PATH.write_text(merge(text, asof, new), encoding="utf-8")
    print(f"[lab] {asof} の本命 {len(new)} 銘柄（新しく出た {sum(1 for r in new if r['new'])}）")


def span(text: str) -> tuple[str | None, set[str]]:
    """記録の最初の日と、出てきた銘柄"""
    recs = [r for r in csv.DictReader(io.StringIO(text)) if r["rule"] == RULE] if text.strip() else []
    return min((r["date"] for r in recs), default=None), {r["code"] for r in recs}


def outcomes(text: str, closes: dict[str, pd.Series], gaps: dict[str, pd.Series], market: pd.Series,
             topix: str, watch: list[str]) -> dict:
    """記録した本命のその後。gaps は 寄り付き ÷ 終値（同じ日）。market は営業日の並びと TOPIX の終値。"""
    out: dict = {"rule": RULE, "signals": [], "events": []}
    recs = [r for r in csv.DictReader(io.StringIO(text)) if r["rule"] == RULE and r["new"] == "1"] if text.strip() else []
    if not recs:
        return out
    px = analysis.align(closes, market)
    c = {t.removesuffix(".T"): s.to_numpy(dtype=float) for t, s in px.items()}
    tp = topix.removesuffix(".T")
    c[tp] = market.to_numpy(dtype=float)
    o = {t.removesuffix(".T"): c[t.removesuffix(".T")] * g.reindex(market.index).to_numpy(dtype=float)
         for t, g in gaps.items() if t.removesuffix(".T") in c}
    pos = {f"{d:%Y-%m-%d}": i for i, d in enumerate(market.index)}
    n = len(market)

    def ret(code: str, i: int, h: int) -> float | None:
        """i の日に出た本命を翌日の寄りで買い、i から h 営業日後の終値まで"""
        if code not in o or i + 1 >= n or i + h >= n:
            return None
        a, b = o[code][i + 1], c[code][i + h]
        return float(b / a - 1) if a > 0 and not np.isnan(b) else None

    def mean(xs) -> float | None:
        xs = [x for x in xs if x is not None]
        return float(np.mean(xs)) if xs else None

    r4 = lambda x: None if x is None else round(x, 4)  # noqa: E731
    by: dict[int, list[str]] = {}
    last = -10 ** 6
    for r in recs:
        i = pos.get(r["date"])
        if i is None:
            continue
        if i - last > GAP:
            out["events"].append({"from": r["date"], "to": r["date"], "n": 0, "i": i})
        ev = out["events"][-1]
        ev["to"], ev["n"], last = r["date"], ev["n"] + 1, i
        by.setdefault(i, []).append(r["code"])
        sig = {"date": r["date"], "code": r["code"], "name": r["name"], "sector": r["sector"], "ev": len(out["events"]) - 1,
               "r": {}, "avg": {}, "topix": {}}
        for h in (*HORIZONS, n - 1 - i):   # 最後は「今のところ」
            k = str(h) if h in HORIZONS else "now"
            if h < 1:
                continue
            x = ret(r["code"], i, h)
            if x is not None:
                sig["r"][k], sig["avg"][k], sig["topix"][k] = r4(x), r4(mean(ret(w, i, h) for w in watch)), r4(ret(tp, i, h))
        sig["held"] = n - 1 - i
        out["signals"].append(sig)
    for ev in out["events"]:
        # 決めた買い方: 3 回に分け、そのとき直近 5 営業日に出た本命（なければ最初の日の本命）を均等に買い、20 営業日ずつ持つ
        a = ev.pop("i")
        if a + PLAN[-1] + PLAN_HOLD < n:
            legs = [[x for i, xs in by.items() if a + k - 5 < i <= a + k and i >= a for x in xs] or by[a] for k in PLAN]
            ev["plan"] = r4(mean(mean(ret(x, a + k, PLAN_HOLD) for x in xs) for k, xs in zip(PLAN, legs)))
            ev["plan_topix"] = r4(mean(ret(tp, a + k, PLAN_HOLD) for k in PLAN))
    return out
