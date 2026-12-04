import yfinance as yf
import pandas as pd
print("now JST", pd.Timestamp.now(tz="Asia/Tokyo"))
for t in ["^N225", "1306.T", "7715.T", "8035.T"]:
    tk = yf.Ticker(t)
    h = tk.history(period="5d", interval="1d", auto_adjust=True)
    print(t, "history:", h["Close"].tail(3).to_dict())
    try:
        fi = tk.fast_info
        print("  fast_info last", fi["lastPrice"], "prev", fi["previousClose"])
    except Exception as e:
        print("  fast_info err", e)
    try:
        inf = tk.info
        print("  info", inf.get("regularMarketPrice"), inf.get("regularMarketTime"), inf.get("regularMarketPreviousClose"))
    except Exception as e:
        print("  info err", e)
