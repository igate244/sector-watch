"""
ニュースの確認。

- GEMINI_API_KEY があるとき: Gemini API に Google 検索をさせて、
  「下げの原因に個別の悪材料があるか」を判定させる（Grounding with Google Search）。
  費用は Google AI Pro の特典（Cloud クレジット 月 $10）から払われる。検索は月 5,000 回まで無料。
- ないとき: Google ニュースの RSS から見出しを集めるだけ（無料・キー不要）。
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
JST = timezone(timedelta(hours=9))
# 株価ページや掲示板など、ニュースではない見出し
NOISE = re.compile(r"株価・株式情報|株価チャート|掲示板|株主優待|企業情報|時系列|みんかぶ|株探|Yahoo!ファイナンス$|IR情報")


class Gemini:
    def __init__(self, key: str, model: str, max_calls: int, thinking: str | None = None):
        self.key = key
        # 考える量（Gemini 3 以降の thinkingLevel: low など）。指定するとトークン＝費用が減る
        self.thinking = thinking
        self.model = model or DEFAULT_MODEL
        self.left = max_calls
        self.used = 0
        self.errors: list[str] = []
        self.searched = False
        # 使ったトークン数（費用の目安を画面に出す用）
        self.tokens_in = 0
        self.tokens_out = 0

    @classmethod
    def from_env(cls) -> "Gemini | None":
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key or os.environ.get("NEWS_MODE", "") == "reuse":
            return None
        return cls(key, os.environ.get("GEMINI_MODEL", "").strip(), int(os.environ.get("NEWS_MAX_CALLS", "30")))

    def ask(self, prompt: str, search: bool = True) -> tuple[str, list[dict]] | None:
        """質問する（既定は Google 検索つき）。戻り値は（本文, 出典）。上限に達したか失敗したら None。"""
        if self.left <= 0:
            return None
        self.left -= 1
        body: dict = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2},
        }
        if search:
            body["tools"] = [{"google_search": {}}]
        if self.thinking:
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self.thinking}
        for attempt in range(2):
            try:
                resp = requests.post(
                    API.format(model=self.model), json=body, timeout=120,
                    headers={"x-goog-api-key": self.key, "Content-Type": "application/json"},
                )
                if resp.status_code == 429:
                    if attempt == 0:
                        time.sleep(30)
                        continue
                    self.left = 0  # 待っても断られるなら上限切れ。残りの銘柄で 30 秒ずつ待ち続けない
                if resp.status_code in (500, 502, 503, 504) and attempt == 0:
                    time.sleep(10)  # 混雑などの一時的な失敗は 1 回だけ聞き直す（失敗した分に費用はかからない）
                    continue
                if resp.status_code == 400 and self.thinking and "think" in resp.text.lower() and attempt == 0:
                    # このモデルが考える量の指定を受け付けないときは、指定なしで聞き直す
                    print(f"[gemini] thinkingLevel={self.thinking} が使えないので外します")
                    self.thinking = None
                    body["generationConfig"].pop("thinkingConfig", None)
                    continue
                if resp.status_code in (400, 401, 402, 403, 404):
                    # キー・支払い・モデル名の問題は何度呼んでも同じなので、この回はもう呼ばない
                    self.left = 0
                    try:
                        detail = resp.json().get("error", {}).get("message", "")
                    except ValueError:
                        detail = resp.text
                    raise RuntimeError(f"HTTP {resp.status_code}: {detail[:300]}")
                resp.raise_for_status()
                self.used += 1
                js = resp.json()
                um = js.get("usageMetadata", {}) or {}
                self.tokens_in += int(um.get("promptTokenCount", 0) or 0)
                self.tokens_out += int(um.get("candidatesTokenCount", 0) or 0) + int(um.get("thoughtsTokenCount", 0) or 0)
                cand = js["candidates"][0]
                text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
                meta = cand.get("groundingMetadata", {}) or {}
                chunks = meta.get("groundingChunks", []) or []
                # 実際に Google 検索したか（検索せず知識だけで答えることがある）
                self.searched = bool(meta.get("webSearchQueries")) or bool(chunks)
                sources = [
                    {"title": c["web"].get("title", ""), "url": c["web"].get("uri", "")}
                    for c in chunks if "web" in c
                ][:5]
                if not text.strip():
                    raise RuntimeError(f"答えが空でした（{cand.get('finishReason', '理由不明')}）")
                return text, sources
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                if self.key in msg:
                    msg = msg.replace(self.key, "***")
                self.errors.append(msg[:300])
                print(f"[gemini] 失敗: {msg[:300]}")
                return None
        return None


def _json_in(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


# 判定の指示を変えたら上げる。番号が違う過去の判定は使い回さず、やり直す
NEWS_VERSION = 2


def _parse_judgment(text: str) -> dict:
    """「判定: / 要約: / 材料:」の形の文章を読む。崩れていても読めるところだけ拾う。"""
    out: dict = {"bad_news": None, "summary": "", "factors": []}
    m = re.search(r"判定[:：]\s*(.+)", text)
    if m:
        v = m.group(1)
        if "なし" in v or "無し" in v:
            out["bad_news"] = False
        elif "あり" in v or "有り" in v:
            out["bad_news"] = True
    m = re.search(r"要約[:：]\s*(.+)", text)
    if m:
        out["summary"] = m.group(1).strip()
    m = re.search(r"材料[:：]\s*(.*)", text, re.S)
    if m:
        items = re.findall(r"^[\s　]*[・\-\*•]\s*(.+)$", m.group(1), re.M)
        out["factors"] = [i.strip() for i in items if i.strip() and "なし" != i.strip()]
    if not out["summary"]:
        out["summary"] = re.sub(r"\s+", " ", text).strip()
    return out


def judge_stock(g: Gemini, st: dict, market_r20: float | None, asof: str) -> dict | None:
    """下げている銘柄について、個別の悪材料があるかを Gemini に調べさせる。

    「JSON だけ出力」と指示すると、Gemini が検索を省いて知識だけで答えることがあった
    （出典ゼロ）。検索してくれる市場概況と同じく、文章で答えさせて形だけ決める。
    """
    d = st["dec"]["20"]
    pct = lambda x: "不明" if x is None else f"{x * 100:+.1f}%"  # noqa: E731
    prompt = (
        f"Google 検索で「{st['name']} 株価」「{st['name']} 決算」などを調べて答えてください。\n"
        f"{st['name']}（東証 {st['code']}、{st['sector']}）の株価は {asof} までの 20 営業日で {pct(d['r'])}。"
        f"同じ期間の TOPIX は {pct(market_r20)}。手元の計算では、市場要因 {pct(d['m'])}・"
        f"セクター要因 {pct(d['s'])}・個別要因 {pct(d['i'])}。\n"
        "直近 3 週間に、この会社固有の悪材料（決算の悪化・業績予想の下方修正・不祥事・格下げ・"
        "公募増資・主要顧客の喪失・訴訟など）があったかを、検索で見つかった記事を根拠に判断してください。"
        "記事で確認できないことは「なし」とします。\n"
        "次の形で、日本語で答えてください。前置きは不要です。\n"
        "判定: 悪材料あり または 悪材料なし\n"
        "要約: 下げの理由（80 字以内）\n"
        "材料:\n・材料を短く（1〜3 個。なければ「・なし」）"
    )
    out = g.ask(prompt)
    if not out:
        return None
    text, sources = out
    searched = g.searched
    data = _parse_judgment(text)
    return {
        "by": "gemini",
        "v": NEWS_VERSION,
        "kind": "drop",
        "asof": asof,
        # 検索していない回答の「悪材料あり」は信用しない（判定は不明扱い）
        "bad_news": data["bad_news"] if searched else None,
        "summary": data["summary"][:200],
        "factors": [f[:60] for f in data["factors"]][:4],
        "sources": sources,
        "searched": searched,
    }


def judge_rise(g: Gemini, st: dict, market_r20: float | None, asof: str) -> dict | None:
    """初動候補（高値圏で上がり始めた銘柄）について、上昇のきっかけになる好材料があるかを調べる。"""
    d = st["dec"]["20"]
    pct = lambda x: "不明" if x is None else f"{x * 100:+.1f}%"  # noqa: E731
    hits = "・".join((st.get("rise") or {}).get("hits", []))
    prompt = (
        f"Google 検索で「{st['name']} 株価」「{st['name']} 決算」「{st['name']} 上方修正」などを調べて答えてください。\n"
        f"{st['name']}（東証 {st['code']}、{st['sector']}）の株価は {asof} までの 20 営業日で {pct(d['r'] if d else None)}"
        f"（TOPIX は {pct(market_r20)}）で、60 日高値圏にある。手元の計算で当てはまった条件: {hits}。\n"
        "直近 1 ヶ月に、この会社固有の好材料（決算の上振れ・業績予想の上方修正・大型受注・新製品・"
        "提携・自社株買い・増配・格上げなど）があったかを、検索で見つかった記事を根拠に判断してください。"
        "記事で確認できないことは「なし」とします。あわせて、上昇に水を差しそうな悪材料があれば材料に書いてください。\n"
        "次の形で、日本語で答えてください。前置きは不要です。\n"
        "判定: 好材料あり または 好材料なし\n"
        "要約: 上がっている理由（80 字以内）\n"
        "材料:\n・材料を短く（1〜3 個。なければ「・なし」）"
    )
    out = g.ask(prompt)
    if not out:
        return None
    text, sources = out
    searched = g.searched
    data = _parse_judgment(text)
    return {
        "by": "gemini",
        "v": NEWS_VERSION,
        "kind": "rise",
        "asof": asof,
        "bad_news": None,
        "good_news": data["bad_news"] if searched else None,  # 「好材料あり」なら True
        "summary": data["summary"][:200],
        "factors": [f[:60] for f in data["factors"]][:4],
        "sources": sources,
        "searched": searched,
    }


def market_comment(g: Gemini, asof: str, n225_r1: float | None, movers: str, midday: bool = False) -> dict | None:
    when = "前場（午前の取引）" if midday else "この日"
    prompt = (
        f"Google 検索で調べて答えてください。{asof} の東京株式市場の{when}について、"
        f"日経平均の前日比は {'不明' if n225_r1 is None else f'{n225_r1 * 100:+.2f}%'}"
        f"{'（前場の終わり時点）' if midday else ''}。\n"
        f"手元のデータで動きが大きかった業種: {movers}\n"
        f"{when}の相場の概況と、主な業種の動きの理由を、日本語 150 字以内でまとめてください。前置きは不要です。"
    )
    out = g.ask(prompt)
    if not out:
        return None
    text, sources = out
    return {"asof": asof, "session": "midday" if midday else "close", "text": text.strip()[:400], "sources": sources}


_rss = {"blocked": False, "last": 0.0}


def headlines(name: str, days: int = 14, limit: int = 5) -> dict | None:
    """Google ニュースの RSS から見出しを拾う（判定はしない）。
    続けて叩くと 429 で断られるので 1 件ごとに少し待つ。一度断られたら、その回はもう取りに行かない。"""
    if _rss["blocked"]:
        return None
    wait = 1.2 - (time.time() - _rss["last"])
    if wait > 0:
        time.sleep(wait)
    _rss["last"] = time.time()
    q = urllib.parse.quote(f"{name} 株")
    url = f"https://news.google.com/rss/search?q={q}&hl=ja&gl=JP&ceid=JP:ja"
    try:
        resp = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        if resp.status_code == 429:
            _rss["blocked"] = True
            print("[rss] Google ニュースに断られた（429）ので、この回は見出しを取りに行きません")
            return None
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except Exception as exc:  # noqa: BLE001
        print(f"[rss] {name}: {exc}")
        return None
    since = datetime.now(JST) - timedelta(days=days)
    items = []
    for it in root.iter("item"):
        try:
            when = parsedate_to_datetime(it.findtext("pubDate") or "")
        except (TypeError, ValueError):
            continue
        title = (it.findtext("title") or "").strip()
        if when < since or NOISE.search(title):
            continue
        items.append({
            "title": title,
            "url": (it.findtext("link") or "").strip(),
            "date": when.astimezone(JST).strftime("%Y-%m-%d"),
        })
    items.sort(key=lambda x: x["date"], reverse=True)
    if not items:
        return None
    return {"by": "rss", "bad_news": None, "summary": "", "factors": [], "sources": items[:limit]}
