"""一時的な検証: 12/3 に買い候補が 0 になった理由"""
from collections import Counter
from pipeline import analysis, prices, watchlist, run

rows, notes, _ = watchlist.load()
vols = {}
closes = prices.download_closes([r["code"] + ".T" for r in rows] + [prices.N225, prices.TOPIX_ETF], volumes=vols)
market = closes.pop(prices.N225); topix = closes.pop(prices.TOPIX_ETF)
bench, name = run.benchmark(market, topix, notes)
print("bench", name)
idx = market.dropna().index
print("== 終値（直近 26 日）")
show = {"TOPIX": bench, "N225": market}
for c in ("8035", "6146", "6976", "6981", "6920", "7011"):
    show[c] = closes[c + ".T"]
for d in idx[-26:]:
    print(d.date(), " ".join(f"{k}:{float(v.reindex(idx).loc[d]):.1f}" for k, v in show.items()))

def cut(d):
    return {k: v.loc[:d] for k, v in closes.items()}, {k: v.loc[:d] for k, v in vols.items()}

def labels(d, b):
    cl, vo = cut(d)
    res = analysis.analyze(rows, cl, b.loc[:d], vo)
    return res, Counter(s["signal"]["label"] for s in res["stocks"])

print("== 日ごとの件数（幅なし） TOPIX / 日経")
for d in idx[-15:]:
    _, ct = labels(d, bench); _, cn = labels(d, market)
    print(d.date(), "TOPIX", dict(ct), "| 日経", dict(cn))

d = idx[-1]
for nm, b in (("TOPIX", bench), ("日経", market)):
    res, _ = labels(d, b)
    print(f"== {d.date()} {nm}: 20日 −6%以下の銘柄")
    for s in sorted(res["stocks"], key=lambda s: ((s.get('dec') or {}).get('20') or {}).get('r', 9)):
        x = (s.get("dec") or {}).get("20")
        if not x or x["r"] > -0.06: continue
        print(f"  {s['code']} {s['name'][:8]} {s['signal']['label']:8s} r{x['r']:+.3f} m{x['m']:+.3f} s{x['s']:+.3f} i{x['i']:+.3f} m+s{x['m']+x['s']:+.3f}")
