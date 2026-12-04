import yfinance as yf
import pandas as pd
print("now JST", pd.Timestamp.now(tz="Asia/Tokyo"))
for t in ["^N225", "1306.T", "7715.T", "8035.T"]:
    r = yf.download(t, period="10d", interval="1d", progress=False, auto_adjust=True)
    print(t); print(r["Close"].tail(4))
    m = yf.download(t, period="5d", interval="5m", progress=False, auto_adjust=True)
    if not m.empty:
        c = m["Close"].iloc[:, 0] if isinstance(m["Close"], pd.DataFrame) else m["Close"]
        c.index = pd.to_datetime(c.index).tz_convert("Asia/Tokyo")
        print(" 5m last by day:", c.dropna().groupby(c.dropna().index.date).last().tail(3).to_dict())
