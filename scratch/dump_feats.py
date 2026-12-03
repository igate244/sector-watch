"""一時的な検証: 10 日向けの調整を試すため、日ごとの指標を書き出す（5 年ぶん）"""
import gzip, csv, math, time
from pathlib import Path
from pipeline import analysis, prices, watchlist, run

analysis.HORIZONS = (1, 5, 10, 15, 20, 60)
rows, notes, _ = watchlist.load()
vols = {}
closes = prices.download_closes([r["code"] + ".T" for r in rows] + [prices.N225, prices.TOPIX_ETF], period="5y", volumes=vols)
market = closes.pop(prices.N225); topix = closes.pop(prices.TOPIX_ETF)
bench, name = run.benchmark(market, topix, notes)
print("bench", name, len(bench), bench.index[0].date(), bench.index[-1].date())
out = Path("scratch/out"); out.mkdir(exist_ok=True)
px = analysis.align(closes, bench)
px["TOPIX"] = bench
px.round(3).to_csv(out / "closes.csv.gz")
idx = bench.dropna().index
days = idx[260:]
t0 = time.time()
with gzip.open(out / "feats.csv.gz", "wt", newline="") as f:
    w = csv.writer(f)
    w.writerow(["date", "code", "sector", "label", "rise"] + [f"{k}{h}" for h in (5, 10, 15, 20) for k in "rmsi"] + ["dd60", "dd20", "vol60"])
    for n, end in enumerate(days):
        sl = {t: s[s.index <= end] for t, s in closes.items()}
        sv = {t: s[s.index <= end] for t, s in vols.items()}
        res = analysis.analyze(rows, sl, bench[bench.index <= end], sv)
        for st in res["stocks"]:
            ser = [v for v in st["series"] if v is not None]
            dd20 = ser[-1] / max(ser[-20:]) - 1 if len(ser) >= 20 else ""
            r = [end.strftime("%Y-%m-%d"), st["code"], st["sector"], st["signal"]["label"], 1 if st["signal"]["label"] == "rise" else 0]
            for h in ("5", "10", "15", "20"):
                d = st["dec"].get(h) or {}
                r += [d.get(k, "") for k in "rmsi"]
            t = st["code"] + ".T"
            rets = closes[t][closes[t].index <= end].pct_change().iloc[-60:].std()
            r += [st["dd60"], round(dd20, 4) if dd20 != "" else "", round(float(rets), 5) if rets == rets else ""]
            w.writerow(r)
        if n % 100 == 0:
            print(n, end.date(), f"{time.time()-t0:.0f}s", flush=True)
print("done", len(days))
