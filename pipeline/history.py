"""
毎晩の判定の履歴。画面に出した判定（Gemini で要注意に変えた分も含む）と Gemini の見立てを、
history/signals.csv に 1 銘柄 1 行で足していく。あとで「本当に出した判定の成績」を測るため。

- 夜（news）の回だけ。Actions の環境変数 SAVE_HISTORY=1 のときに run.py から呼ぶ
- 同じ日付をもう一度書くとき（手動の Run workflow など）は、その日の行を入れ替える
- 判定なし（none）の銘柄は書かない。成績を測るときの株価は、あとで取り直せばよい
- コミットと push は Actions（.github/workflows/update.yml）が行う
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "history" / "signals.csv"

COLUMNS = [
    "date",          # 終値の日付（asof）
    "code", "name", "sector",
    "signal",        # buy / caution / rise / watch（画面に出したもの。Gemini の悪材料で要注意にした分を含む）
    "days",          # 今の判定が何営業日目か（成績表のやり直し計算から。分からなければ空）
    "last",          # その日の終値
    "r20", "m20", "s20", "i20",   # 20 日の騰落率と内訳（地合い・セクター・個別）
    "z20",           # 20 日の下げの珍しさ
    "bench",         # 地合いの物差し（topix / n225）
    "news_bad",      # Gemini が個別の悪材料を見つけたか（1 / 0 / 空＝不明・未確認）
    "news_good",     # 初動候補で好材料を見つけたか（1 / 0 / 空）
    "pick_view",     # Gemini の見立て（買い / 様子見 / 見送り / 空＝対象外）
    "pick_conf",     # その自信 1〜5
    "top3",          # Gemini のお勧め上位 3 の順位（1〜3 / 空）
    "strict",        # 買い候補のうち厳選（10 日向け）なら 1（v0.26〜。それより前の行は空）
]


def _num(x: object, nd: int = 4) -> str:
    if x is None:
        return ""
    try:
        return f"{float(x):.{nd}f}".rstrip("0").rstrip(".") if nd else str(int(x))
    except (TypeError, ValueError):
        return ""


def _flag(x: object) -> str:
    return "" if x is None else ("1" if x else "0")


def rows(asof: str, stocks: list[dict], picks: dict | None, bench: str) -> list[dict]:
    """その晩に画面に出した判定を、履歴の行にする。"""
    items: dict[str, dict] = {}
    top: dict[str, int] = {}
    if picks and picks.get("asof") == asof:  # 前の日の見立てを今日のものとして書かない
        items = {it["code"]: it for it in picks.get("items") or []}
        top = {t["code"]: i + 1 for i, t in enumerate(picks.get("top3") or [])}
    out = []
    for st in stocks:
        sig = st["signal"]
        if sig["label"] == "none":
            continue
        d = (st.get("dec") or {}).get("20") or {}
        n = st.get("news") or {}
        gem = n.get("by") == "gemini" and n.get("asof") == asof
        it = items.get(st["code"]) or {}
        out.append({
            "date": asof,
            "code": st["code"], "name": st["name"], "sector": st["sector"],
            "signal": sig["label"],
            "days": _num(sig.get("days"), 0),
            "last": _num(st.get("last"), 2),
            "r20": _num(d.get("r")), "m20": _num(d.get("m")), "s20": _num(d.get("s")), "i20": _num(d.get("i")),
            "z20": _num(st.get("z20"), 2),
            "bench": bench,
            "news_bad": _flag(n.get("bad_news")) if gem else "",
            "news_good": _flag(n.get("good_news")) if gem else "",
            "pick_view": it.get("view") or "",
            "pick_conf": _num(it.get("conf"), 0),
            "top3": str(top[st["code"]]) if st["code"] in top else "",
            "strict": "1" if sig.get("strict") else "",
        })
    return out


def merge(old_text: str, new_rows: list[dict]) -> str:
    """既存の CSV に new_rows を足す。同じ日付の行は入れ替える。日付・判定・コードの順に並べる。"""
    dates = {r["date"] for r in new_rows}
    kept = []
    if old_text.strip():
        for r in csv.DictReader(io.StringIO(old_text)):
            if r.get("date") not in dates:
                kept.append({c: r.get(c, "") or "" for c in COLUMNS})
    order = {"buy": 0, "caution": 1, "rise": 2, "watch": 3}
    allrows = kept + new_rows
    allrows.sort(key=lambda r: (r["date"], order.get(r["signal"], 9), r["code"]))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(allrows)
    return buf.getvalue()


def streak(text: str, code: str, label: str, asof: str, dates: list[str]) -> dict | None:
    """画面に出した判定が asof まで何営業日続いているかを、履歴からさかのぼって数える。
    成績のやり直し計算では分からない「Gemini の悪材料で要注意に変わった銘柄」のため。dates は営業日（古い順）。"""
    if not text.strip():
        return None
    past = {(r["date"], r["code"]): r["signal"] for r in csv.DictReader(io.StringIO(text))}
    first = min(d for d, _ in past) if past else asof
    start, n = asof, 1
    for d in reversed([x for x in dates if first <= x < asof]):
        if past.get((d, code)) != label:
            break
        start, n = d, n + 1
    return {"label": label, "date": start, "days": n, "capped": n > 1 and start == first}


def save(new_rows: list[dict], path: Path | None = None) -> None:
    path = path or PATH
    if not new_rows:
        print("[history] 書く判定がありません")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    path.write_text(merge(old, new_rows), encoding="utf-8")
    print(f"[history] {new_rows[0]['date']} の判定 {len(new_rows)} 件を {path.parent.name}/{path.name} に書きました")
