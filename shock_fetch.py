import csv, time, pandas as pd, yfinance as yf
w=[r for r in csv.DictReader(open("config/watchlist.csv",encoding="utf-8-sig"))]
T=[r["コード"]+".T" for r in w]+["^N225","1306.T","^TOPX"]
C,V=[],[]
for i in range(0,len(T),25):
    b=T[i:i+25]
    for a in range(3):
        d=yf.download(b,start="2005-01-01",auto_adjust=True,group_by="column",threads=True,progress=False)
        if len(d): break
        time.sleep(20)
    C.append(d["Close"]); V.append(d["Volume"]); time.sleep(2)
c=pd.concat(C,axis=1); v=pd.concat(V,axis=1)
cap={}
for t in T[:-3]:
    try: cap[t]=float(yf.Ticker(t).fast_info["marketCap"])
    except Exception as e: print("cap",t,e)
pd.to_pickle({"close":c,"volume":v,"cap":cap},"px.pkl.gz")
print(c.shape,c.index[0],c.index[-1],len(cap)); print(c.notna().idxmax().astype(str).str[:4].value_counts().sort_index().to_string()); print(c[["^N225","1306.T"]].notna().sum())
