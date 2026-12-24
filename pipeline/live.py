"""本物の記録の成績。毎晩、実際に画面に出した判定（history/signals.csv）のその後を数える。

track.py は「今の判定の決まりを過去に当てはめたらどうだったか」のやり直しで、Gemini の判断は入らない。
こちらは実際に出したものなので、Gemini の見立て（買い・様子見・見送り）とお勧め上位 3 も測れる。

- 数え方は track.py と同じ: 新しく出た日から 5・10・20 日後に TOPIX より上がったか
- 比べる相手（基準）は、記録のある日の監視銘柄すべて
- 株価がもう取れない銘柄は数えない
"""
from __future__ import annotations

import csv
import io

import pandas as pd

from . import analysis, track

HORIZONS = track.HORIZONS
VIEWS = {"買い": "view_buy", "様子見": "view_wait", "見送り": "view_skip"}
GROUPS = ("buy", "strict", "rise", "caution", "watch", "top3", *VIEWS.values())


def _groups(r: dict) -> set[str]:
    """履歴の 1 行が入る組（買い候補で厳選で見立ても買い、のように複数に入る）"""
    out = {r["signal"]} if r["signal"] in track.LABELS else set()
    if r.get("strict") == "1":
        out.add("strict")
    if r.get("top3"):
        out.add("top3")
    if r.get("pick_view") in VIEWS:
        out.add(VIEWS[r["pick_view"]])
    return out


def codes(text: str) -> set[str]:
    return {r["code"] for r in csv.DictReader(io.StringIO(text))} if text.strip() else set()


def outcomes(text: str, closes: dict[str, pd.Series], market: pd.Series, watch: list[str]) -> dict | None:
    """text は signals.csv の中身。market は物差し（TOPIX）。watch は基準に使う今の銘柄コード。"""
    if not text.strip():
        return None
    by_date: dict[str, dict[str, dict]] = {}
    for r in csv.DictReader(io.StringIO(text)):
        by_date.setdefault(r["date"], {})[r["code"]] = r
    px = {t.removesuffix(".T"): s.to_numpy(dtype=float) for t, s in analysis.align(closes, market).items()}
    mk = market.to_numpy(dtype=float)
    pos = {f"{d:%Y-%m-%d}": i for i, d in enumerate(market.index)}

    def fwd(code: str, i: int, h: int) -> float | None:
        p = px.get(code)
        if p is None or i + h >= len(mk) or pd.isna(p[i]) or pd.isna(p[i + h]):
            return None
        return float((p[i + h] / p[i] - 1) - (mk[i + h] / mk[i] - 1))

    hits: dict[str, dict[int, list[float]]] = {g: {h: [] for h in HORIZONS} for g in GROUPS}
    base: dict[int, list[float]] = {h: [] for h in HORIZONS}
    issued = dict.fromkeys(GROUPS, 0)
    dates = sorted(by_date)
    prev: dict[str, set[str]] | None = None
    for d in dates:
        now = {c: _groups(r) for c, r in by_date[d].items()}
        i = pos.get(d)
        if i is not None:
            for c in watch:
                for h in HORIZONS:
                    if (f := fwd(c, i, h)) is not None:
                        base[h].append(f)
            for c, gs in now.items():
                if prev is None:
                    # 記録を始めた日は、前から続いていた判定を「新しく出た」と数えない
                    new = gs if by_date[d][c].get("days") == "1" else set()
                else:
                    new = gs - prev.get(c, set())
                for g in new:
                    issued[g] += 1
                    for h in HORIZONS:
                        if (f := fwd(c, i, h)) is not None:
                            hits[g][h].append(f)
        prev = now
    return {
        "from": dates[0], "to": dates[-1], "days": len(dates),
        "base": {str(h): track._stats(base[h]) for h in HORIZONS},
        "signals": {g: {str(h): track._stats(hits[g][h]) for h in HORIZONS} for g in GROUPS},
        # 新しく出した回数（結果待ちを含む）
        "issued": issued,
    }
