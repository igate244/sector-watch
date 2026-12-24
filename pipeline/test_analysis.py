"""
合成データで判定を確かめる。  python -m pipeline.test_analysis
"""

import numpy as np
import pandas as pd

from . import analysis, watchlist

rng = np.random.default_rng(0)
idx = pd.bdate_range("2025-01-01", periods=300)


def walk(daily: np.ndarray, start: float = 1000.0) -> pd.Series:
    return pd.Series(start * np.cumprod(1 + daily), index=idx)


def main() -> None:
    m = rng.normal(0.0003, 0.01, len(idx))
    m[-20:] = -0.004                      # 直近 20 日、日経がじり安（約 -8%）
    market = walk(m, 40000)

    def stock(extra_last20: float, noise: float = 0.004) -> pd.Series:
        d = m + rng.normal(0, noise, len(idx))
        d[-20:] += extra_last20
        return walk(d)

    closes = {
        "1001.T": stock(0.0),              # 地合いにつられただけ → 買い候補
        "1002.T": stock(0.0),
        "1003.T": stock(-0.006),           # 個別に大きく下げた → 要注意
        "1004.T": stock(0.0),
    }
    # 初動: 地合いと無関係に、じり高 → 静かなもみ合い → 出来高を伴って高値を抜ける
    d = np.full(len(idx), 0.0015) + rng.normal(0, 0.006, len(idx))
    d[-40:-3] = rng.normal(0, 0.002, 37)
    d[-3:] = [0.025, 0.012, 0.008]
    closes["2001.T"] = walk(d)
    vol = pd.Series(1e6, index=idx)
    vol.iloc[-3:] = 3e6
    volumes = {"2001.T": vol}
    watch = [{"sector": "テスト", "code": t[:4], "name": t, "memo": ""} for t in closes if t != "2001.T"]
    watch.append({"sector": "上昇", "code": "2001", "name": "初動", "memo": ""})
    res = analysis.analyze(watch, closes, market, volumes)
    got = {s["code"]: s for s in res["stocks"]}
    for code, s in got.items():
        d = s["dec"]["20"]
        assert abs(d["m"] + d["s"] + d["i"] - d["r"]) < 1e-3, "3 つを足すと騰落率に戻ること"
        print(code, s["signal"]["label"], s["signal"]["reason"])
    assert got["1001"]["signal"]["label"] == "buy"
    assert got["1003"]["signal"]["label"] == "caution"
    assert got["2001"]["signal"]["label"] == "rise", got["2001"]["rise"]
    assert "出来高 3.0 倍" in got["2001"]["rise"]["hits"]
    for code in ("1001", "1003"):
        assert got[code]["rise"] is None, "下げている銘柄は初動候補にしない"

    rows, errors = watchlist.parse("セクター,コード,銘柄名\n半導体,８０３５,\n半導体,130a,\n半導体,12,\n,,\n半導体,8035,\n")
    assert [r["code"] for r in rows] == ["8035", "130A"], rows
    assert len(errors) == 2, errors
    print("OK")




def test_earnings_estimate_not_promoted() -> None:
    """前回の「目安」の決算日を、次の回で本当の予定日として扱わない。"""
    from datetime import date
    from . import events
    events.fetch_jpx_kessan = lambda: {}
    rows = [{"code": "6503", "name": "三菱電機"}]
    prev = [{"code": "6503", "earnings": {"last": "2026-10-30", "next": "2027-01-29", "next_est": True}}]
    e = events.earnings(rows, prev, date(2026, 11, 17))
    assert e["6503"].get("next_est") is True, e
    assert not [x for x in events.build(rows, e, date(2026, 11, 17)) if x["kind"] == "earnings"]
    # 出どころの印が無い next（古いデータ）も信用しない
    prev = [{"code": "6503", "earnings": {"last": "2026-10-30", "next": "2027-01-29"}}]
    assert events.earnings(rows, prev, date(2026, 11, 17))["6503"].get("next_est") is True
    # JPX で確かめた予定日は引き継ぐ
    prev = [{"code": "6503", "earnings": {"next": "2026-11-20", "kind": "第2四半期", "confirmed": True}}]
    e = events.earnings(rows, prev, date(2026, 11, 17))
    assert e["6503"]["next"] == "2026-11-20" and not e["6503"].get("next_est"), e



def test_picks_parse():
    """Gemini の見立ての読み取り（形が少し崩れていても拾う）"""
    from . import picks
    v = picks._parse_view(
        "見解: 様子見\n自信: ４\n要約: 業種につられた下げだが決算前で慎重に\n"
        "根拠:\n・PBR1倍割れ\n・受注は堅調\nリスク:\n・11/27 の決算\n"
    )
    assert v["view"] == "様子見" and v["conf"] == 4, v
    assert v["reasons"] == ["PBR1倍割れ", "受注は堅調"] and v["risks"] == ["11/27 の決算"], v
    st = [{"signal": {"label": "buy"}, "z20": z, "code": c} for c, z in (("A", -1.0), ("B", -3.0), ("C", None))]
    st.append({"signal": {"label": "watch"}, "z20": -9, "code": "D"})
    assert [s["code"] for s in picks.top_buys(st, 2)] == ["B", "A"]
    same = [{"signal": {"label": "buy"}, "z20": -float(i), "code": f"S{i}", "sector": "X" if i < 5 else "Y"} for i in range(8)]
    got = [s["code"] for s in picks.top_buys(same, 4, per_sector=3)]
    assert got == ["S7", "S6", "S5", "S4"], got  # Y が 3 つまで → 次の X
    secs = [s["sector"] for s in picks.top_buys(same, 6, per_sector=3)]
    assert secs.count("X") <= 3 and secs.count("Y") <= 3 and len(secs) == 6, secs


def test_hysteresis():
    """入りと抜けに幅: 前の日に買い候補なら −5% まで、要注意なら個別 −4.5% までは続ける"""
    d = {"r": -0.05, "m": -0.03, "s": -0.01, "i": -0.01}          # −6% には届かないが −5% 以下
    assert analysis.classify(d, None, -0.05)[0] != "buy"
    assert analysis.classify(d, None, -0.05, prev="buy")[0] == "buy"
    up = {"r": -0.035, "m": -0.03, "s": -0.01, "i": 0.005}        # −5% より戻った → 外れる
    assert analysis.classify(up, None, -0.05, prev="buy")[0] != "buy"
    c = {"r": -0.07, "m": -0.01, "s": -0.01, "i": -0.045}          # 個別 −5% には届かない
    assert analysis.classify(c, None, -0.08)[0] != "caution"
    assert analysis.classify(c, None, -0.08, prev="caution")[0] == "caution"
    # 新しく入る条件は変わらない
    assert analysis.classify({"r": -0.07, "m": -0.04, "s": -0.01, "i": -0.02}, None, -0.08)[0] == "buy"


def test_strict():
    """厳選: 買い候補のうち 20 日 −10% 以下かつ直近 5 日 −3% 以下だけ"""
    d20 = {"r": -0.12, "m": -0.06, "s": -0.04, "i": -0.02}
    assert analysis.is_strict("buy", d20, {"r": -0.04})
    assert not analysis.is_strict("buy", d20, {"r": -0.01})                       # もう下げ止まっている
    assert not analysis.is_strict("buy", {**d20, "r": -0.08}, {"r": -0.04})      # 下げが浅い
    assert not analysis.is_strict("caution", d20, {"r": -0.04})                   # 買い候補でない
    assert not analysis.is_strict("buy", d20, None)


def test_history():
    """毎晩の判定の履歴: 判定なしは書かない・同じ日付は入れ替える・Gemini の見立てと上位 3 を残す"""
    from . import history
    st = [
        {"code": "8035", "name": "東京エレクトロン", "sector": "半導体・電子部品", "last": 30000.0, "z20": -2.31,
         "signal": {"label": "buy", "reason": "", "days": 3}, "dec": {"20": {"r": -0.12, "m": -0.05, "s": -0.04, "i": -0.03}},
         "news": {"by": "gemini", "asof": "2026-12-02", "bad_news": False}},
        {"code": "7203", "name": "トヨタ", "sector": "自動車", "last": 3000.0, "z20": 0.1,
         "signal": {"label": "none", "reason": ""}, "dec": {"20": {"r": 0.01, "m": 0.0, "s": 0.0, "i": 0.01}}},
        {"code": "6503", "name": "三菱電機", "sector": "重電", "last": 4000.0, "z20": -1.0,
         "signal": {"label": "caution", "reason": ""}, "dec": {"20": None},
         "news": {"by": "gemini", "asof": "2026-12-01", "bad_news": True}},  # 前の日の確認は空欄にする
    ]
    pk = {"asof": "2026-12-02", "items": [{"code": "8035", "view": "様子見", "conf": 3}], "top3": [{"code": "8035", "reason": ""}]}
    rows = history.rows("2026-12-02", st, pk, "topix")
    assert [r["code"] for r in rows] == ["8035", "6503"], rows
    r = rows[0]
    assert (r["signal"], r["days"], r["news_bad"], r["pick_view"], r["pick_conf"], r["top3"], r["bench"]) == \
        ("buy", "3", "0", "様子見", "3", "1", "topix"), r
    assert rows[1]["news_bad"] == "" and rows[1]["r20"] == "", rows[1]
    # 前の日の見立ては今日の行に入れない
    assert history.rows("2026-12-03", st, pk, "topix")[0]["pick_view"] == ""
    text = history.merge("", rows)
    text = history.merge(text, history.rows("2026-12-03", st[:1], None, "topix"))
    text = history.merge(text, rows[:1])  # 同じ日をもう一度 → 入れ替え（三菱電機の行は消える）
    lines = text.strip().split("\n")
    assert lines[0].startswith("date,code,name"), lines[0]
    assert [ln.split(",")[:2] for ln in lines[1:]] == [["2026-12-02", "8035"], ["2026-12-03", "8035"]], lines


def test_benchmark():
    """物差しは TOPIX。取れないときだけ日経平均に戻し、注意書きを出す"""
    from . import run
    n = pd.Series(np.linspace(40000, 41000, 300), index=idx)
    t = pd.Series(np.linspace(2800, 2900, 298), index=idx[:-2])  # 最新 2 日が欠けている
    notes: list[str] = []
    b, name = run.benchmark(n, t, notes)
    assert name == "topix" and b.index.equals(n.index) and b.iloc[-1] == t.iloc[-1] and not notes
    # 10 分割が株価に反映されていなくても、前の値を割り戻してつなぐ
    from . import prices
    raw = pd.Series([3000.0, 3030.0, 303.0, 306.0], index=idx[:4])
    fixed = prices.fix_splits(raw)
    assert list(fixed.round(1)) == [300.0, 303.0, 303.0, 306.0], list(fixed)
    b, name = run.benchmark(n, None, notes)
    assert name == "n225" and b is n and len(notes) == 1


def test_history_reuse():
    """長い履歴は週 1 回・銘柄追加・分割のときだけ取り直す"""
    import pandas as pd
    from . import run
    h = {"asof": "2026-12-24", "codes": ["1111"], "dates": ["2026-12-22", "2026-12-23"], "close": {"1111": [990.0, 1000.0]}}
    c = lambda v: {"1111.T": pd.Series([v], index=[pd.Timestamp("2026-12-23")])}  # noqa: E731
    assert run.history_stale(h, ["1111"], "2026-12-25", c(995.0)) is None
    assert run.history_stale(None, ["1111"], "2026-12-25", c(995.0))
    assert run.history_stale(h, ["1111"], "2026-12-31", c(995.0))
    assert run.history_stale(h, ["1111", "2222"], "2026-12-25", c(995.0))
    assert run.history_stale(h, ["1111"], "2026-12-25", c(500.0))


if __name__ == "__main__":
    main()
    test_earnings_estimate_not_promoted()
    print("決算の目安: OK")
    test_picks_parse()
    print("Gemini の見立ての読み取り: OK")
    test_hysteresis()
    print("入りと抜けの幅: OK")
    test_strict()
    print("厳選: OK")
    test_history()
    print("判定の履歴: OK")
    test_benchmark()
    print("物差し（TOPIX）: OK")
    test_history_reuse()
    print("長い履歴の使い回し: OK")
