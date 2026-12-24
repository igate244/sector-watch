"""判定の成績表（バックテスト）。

過去の毎日に、その日までの株価だけで今と同じ判定をやり直し、判定が「新しく出た日」から
5・10・20 日後に TOPIX より上がったか（TOPIX 比）を数える。2026-12 までは日経平均と比べていた。
厳選（買い候補のうち 10 日向けに絞ったもの）は "strict" として別に数える。

- 同じ銘柄が何日も続けて同じ判定のときは、最初の日だけ数える（同じ下げを何度も数えないため）
- ニュース（Gemini）で要注意に変わった分は、過去にさかのぼれないので入らない
- 比べる相手（基準）は「同じ日の監視銘柄すべて」の TOPIX 比
- market には物差し（TOPIX）を渡す
- 出力は data/track.json（成績タブを開いたときだけ読む）
"""
from __future__ import annotations

import time

import pandas as pd

from . import analysis

HORIZONS = (5, 10, 20)
LABELS = ("buy", "rise", "caution", "watch")
GROUPS = LABELS + ("strict",)  # strict は買い候補のうちの厳選


def _stats(xs: list[float]) -> dict | None:
    if not xs:
        return None
    s = pd.Series(xs)
    return {"n": int(len(s)), "mean": round(float(s.mean()), 5), "median": round(float(s.median()), 5),
            "win": round(float((s > 0).mean()), 4)}


def backtest(rows: list[dict], closes: dict[str, pd.Series], market: pd.Series,
             volumes: dict[str, pd.Series] | None = None, days: int = 120) -> dict:
    t0 = time.time()
    idx = market.index
    names = {r["code"]: r["name"] for r in rows}
    sector = {r["code"]: r["sector"] for r in rows}
    panel = analysis.Panel.build(rows, closes, market)
    px = {t: panel.px[t].to_numpy() for t in panel.px.columns}
    mk = market.to_numpy()
    # その日の判定（code -> label）を日ごとに
    # 前の日の判定を次の日に渡す（入りと抜けの幅）。最初の日は前の日が無いので幅なし
    daily: list[tuple[pd.Timestamp, dict[str, str]]] = []
    strict_daily: list[set[str]] = []  # その日に厳選だった銘柄
    for n in range(max(1, len(idx) - days + 1), len(idx) + 1):
        end = idx[n - 1]
        # 出来高は計算の中でその日までの営業日にそろえるので、切らずに渡してよい
        res = analysis.analyze(rows, None, None, volumes, prev_labels=daily[-1][1] if daily else None,
                               panel=panel.upto(n), light=True)
        daily.append((end, {st["code"]: st["signal"]["label"] for st in res["stocks"]}))
        strict_daily.append({st["code"] for st in res["stocks"] if st["signal"].get("strict")})

    pos = {d: i for i, d in enumerate(idx)}

    def fwd(code: str, d: pd.Timestamp, h: int) -> float | None:
        t = code + ".T"
        i = pos[d]
        if t not in px or i + h >= len(idx):
            return None
        a, b = px[t][i], px[t][i + h]
        ma, mb = mk[i], mk[i + h]
        if pd.isna(a) or pd.isna(b):
            return None
        return float((b / a - 1) - (mb / ma - 1))

    hits: dict[str, dict[int, list[float]]] = {k: {h: [] for h in HORIZONS} for k in GROUPS}
    base: dict[int, list[float]] = {h: [] for h in HORIZONS}
    events: list[dict] = []
    prev: dict[str, str] = {}
    prev_strict: set[str] = set()
    for (d, labels), strict in zip(daily, strict_daily):
        for code, lab in labels.items():
            for h in HORIZONS:
                f = fwd(code, d, h)
                if f is not None:
                    base[h].append(f)
            new = lab in LABELS and prev.get(code) != lab  # 新しく出た日だけ
            new_strict = code in strict and code not in prev_strict
            if not (new or new_strict):
                continue
            fw = {h: fwd(code, d, h) for h in HORIZONS}
            for h, f in fw.items():
                if f is None:
                    continue
                if new:
                    hits[lab][h].append(f)
                if new_strict:
                    hits["strict"][h].append(f)
            if new and lab != "watch":
                events.append({"date": d.strftime("%Y-%m-%d"), "code": code, "name": names.get(code, code),
                               "sector": sector.get(code, ""), "label": lab,
                               **({"strict": True} if code in strict else {}),
                               **{f"fwd{h}": None if f is None else round(f, 4) for h, f in fw.items()}})
        prev = labels
        prev_strict = strict

    # 今の判定が何日前から続いているか（code -> 始まった日・何日目）。最大でさかのぼった日数まで
    since: dict[str, dict] = {}
    if daily:
        for code, lab in daily[-1][1].items():
            if lab not in LABELS:
                continue
            n = 0
            for d, labels in reversed(daily):
                if labels.get(code) != lab:
                    break
                n += 1
            start = daily[len(daily) - n][0]
            since[code] = {"label": lab, "date": start.strftime("%Y-%m-%d"), "days": n, "capped": n == len(daily)}

    out = {
        "since": since,
        # 前の営業日の判定（今日の計算の「入りと抜けの幅」に使う。latest.json には入れない）
        "prev_labels": daily[-2][1] if len(daily) >= 2 else {},
        "asof": idx[-1].strftime("%Y-%m-%d"),
        "from": daily[0][0].strftime("%Y-%m-%d") if daily else None,
        "days": len(daily),
        "horizons": list(HORIZONS),
        "base": {str(h): _stats(base[h]) for h in HORIZONS},
        "signals": {k: {str(h): _stats(hits[k][h]) for h in HORIZONS} for k in GROUPS},
        # 結果（10 日後。画面に出す早いほうの列）が出たものを新しい順に。結果待ちは件数だけ
        "recent": sorted((e for e in events if e["fwd10"] is not None), key=lambda e: e["date"], reverse=True)[:200],
        "pending": sum(1 for e in events if e["fwd10"] is None),
    }
    print(f"[track] {len(daily)} 日ぶんの判定をやり直しました（{time.time() - t0:.1f} 秒）")
    return out
