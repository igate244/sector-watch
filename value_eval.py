"""割安の検証。先に決めた比べ方: 同業 10 銘柄の中で安い 1/3・高い 1/3。基準は同じ日の監視銘柄の平均。
利回り＝過去 365 日の配当 ÷ その日の株価。PER・PBR＝決算期末から 90 日たった最新の年度決算 ÷（今の株数 × 分割調整後の株価）"""
import csv, time, warnings, numpy as np, pandas as pd, yfinance as yf
warnings.filterwarnings("ignore")
from pipeline import analysis as A
W=[r for r in csv.DictReader(open("config/watchlist.csv",encoding="utf-8-sig"))]
rows=[dict(code=r["コード"],name=r["銘柄名"],sector=r["セクター"],memo="") for r in W]; T=[r["code"]+".T" for r in rows]
def dl(ts,**k):
    for a in range(3):
        d=yf.download(ts,start="2008-01-01",group_by="column",threads=True,progress=False,**k)
        if len(d): return d
        time.sleep(15)
adj,raw,dv=[],[],[]
for i in range(0,len(T),30):
    b=T[i:i+30]; adj.append(dl(b,auto_adjust=True)["Close"]); d=dl(b,auto_adjust=False,actions=True); raw.append(d["Close"]); dv.append(d["Dividends"]); time.sleep(1)
f=lambda x:(lambda z:z.set_axis(pd.to_datetime(z.index).tz_localize(None)))(pd.concat(x,axis=1))
adj,raw,dv=f(adj),f(raw),f(dv)
tp=dl(["1306.T","^N225"],auto_adjust=True)["Close"]; tp.index=pd.to_datetime(tp.index).tz_localize(None)
n=tp["^N225"].dropna(); t=tp["1306.T"].reindex(n.index).ffill().dropna(); r=t.pct_change(); r[r.abs()>.35]=0; tp=(1+r.fillna(0)).cumprod()*100
closes={c:adj[c].dropna() for c in T if c in adj}
P=A.Panel.build(rows,closes,tp); px=P.px; idx=px.index; X=px.values; cols=list(px.columns); Tm=tp.values
R=raw[cols].reindex(idx).ffill(limit=5); D=dv[cols].reindex(raw.index).fillna(0)
dy=(D.rolling("365D").sum().reindex(idx).ffill(limit=5)/R).values
dy[:260]=np.nan
ep=np.full(X.shape,np.nan); bp=ep.copy(); got=0; first=[]
for j,c in enumerate(cols):
    try:
        k=yf.Ticker(c); sh=float(k.fast_info["shares"]); inc=k.income_stmt; bs=k.balance_sheet
        ni=inc.loc["Net Income Common Stockholders" if "Net Income Common Stockholders" in inc.index else "Net Income"].dropna(); eq=bs.loc["Stockholders Equity"].dropna()
        for s,out in((ni,ep),(eq,bp)):
            for d,v in s.sort_index().items():
                a=idx.searchsorted(pd.Timestamp(d)+pd.Timedelta(days=90)); b=idx.searchsorted(pd.Timestamp(d)+pd.Timedelta(days=90+400))
                out[a:b,j]=v/(sh*R.values[a:b,j])
        got+=1; first.append(str(ni.index.min())[:4])
    except Exception as e: print("決算なし",c,type(e).__name__,str(e)[:60])
print("期間",idx[0].date(),idx[-1].date(),"決算が取れた",got,"/",len(cols),pd.Series(first).value_counts().to_dict())
q=lambda M:np.nanquantile(M[-1],[.1,.5,.9]).round(4) if np.isfinite(M[-1]).any() else None
print("今の分布（10%・真ん中・90%） 利回り",q(dy)," 益回り",q(ep)," 純資産/時価",q(bp))
sec=np.array([next(r["sector"] for r in rows if r["code"]+".T"==c) for c in cols])
def third(M,neg_ok=True):
    """同業の中での順位（1=いちばん安い）。+1 安い 1/3、−1 高い 1/3"""
    Z=np.zeros(M.shape,int)
    for s in set(sec):
        J=np.flatnonzero(sec==s); m=pd.DataFrame(M[:,J]); rk=m.rank(axis=1,pct=True,ascending=False).values; cnt=m.notna().sum(axis=1).values[:,None]
        z=np.where(cnt<6,0,np.where(rk<=.34,1,np.where(rk>.67,-1,0))); z[np.isnan(M[:,J])]=0; Z[:,J]=z
    return Z
V={"配当利回り":third(dy),"PER":third(ep),"PBR":third(bp)}
V["3つのうち2つ以上"]=np.where(sum((v==1).astype(int) for v in V.values())>=2,1,np.where(sum((v==-1).astype(int) for v in V.values())>=2,-1,0))
okv={"配当利回り":np.isfinite(dy),"PER":np.isfinite(ep),"PBR":np.isfinite(bp),"3つのうち2つ以上":np.isfinite(dy)&np.isfinite(ep)&np.isfinite(bp)}
# 判定
prev={}; lab={}; ci={c[:-2]:j for j,c in enumerate(cols)}
for m in range(262,len(idx)+1):
    lo=max(0,m-320); p=A.Panel(px.iloc[lo:m],P.rets.iloc[lo:m],tp.iloc[lo:m],P.mret.iloc[lo:m]); now={}
    for s in A.analyze(rows,None,None,prev_labels=prev,panel=p,light=True)["stocks"]:
        l=s["signal"]["label"]; now[s["code"]]=l
        if l=="buy" and prev.get(s["code"])!="buy": lab[(m-1,ci[s["code"]])]=(bool(s["signal"].get("strict")),s["dec"]["20"]["m"])
    prev=now
H=(10,20,60,120,250); yr=idx.year.values; pc=lambda x:f"{x*100:+5.1f}"
F={h:np.vstack([X[h:]/X[:-h]-1,np.full((h,X.shape[1]),np.nan)]) for h in H}; AV={h:np.nanmean(F[h],axis=1) for h in H}; TF={h:np.concatenate([Tm[h:]/Tm[:-h]-1,np.full(h,np.nan)]) for h in H}
def show(nm,E,yrs=None):
    o=[]
    for h in H:
        by={}
        for i,j in E:
            if yrs and not yrs[0]<=yr[i]<=yrs[1]: continue
            v=F[h][i,j]
            if not np.isnan(v): by.setdefault(i,[]).append((v-AV[h][i],v-TF[h][i]))
        a=[x for z in by.values() for x in z]
        o.append(f"{h}日 平均との差{pc(np.mean([np.mean([x[0] for x in z]) for z in by.values()]))} 勝{np.mean([x[1]>0 for x in a])*100:3.0f}% (n{len(a)}・日{len(by)})" if a else f"{h}日 -")
    print(f"  {nm:22s}"," | ".join(o))
allE=[(i,j) for i in range(262,len(X),5) for j in range(X.shape[1]) if not np.isnan(X[i,j])]; buy=list(lab); st=[e for e in buy if lab[e][0]]
dd=(tp/tp.rolling(250,min_periods=60).max()-1).values; shock=[e for e in allE if dd[e[0]]<=-.15]
print("\n勝率は TOPIX より上がった割合。差は同じ日の監視銘柄の平均との差（日ごとに均す）")
for k,z in V.items():
    ok=okv[k]; ys=sorted({yr[i] for i in np.flatnonzero(ok.any(axis=1)) if i>=262}); print(f"\n■ {k}（{ys[0]}〜{ys[-1]}）" if ys else f"\n■ {k} なし")
    for nm,E in(("全銘柄",allE),("買い候補",buy),("厳選",st),("TOPIX −15%以下の日",shock)):
        E=[e for e in E if ok[e]]
        show(nm+" 全部",E); show(nm+" 安い1/3",[e for e in E if z[e]==1]); show(nm+" 高い1/3",[e for e in E if z[e]==-1])
print("\n■ 年代別 配当利回り")
for ys in((2010,2012),(2013,2017),(2018,2020),(2021,2023),(2024,2026)):
    print(ys)
    for nm,E in(("全銘柄",allE),("買い候補",buy)):
        for a,b in((1,"安い"),(-1,"高い")): show(f"{nm} {b}",[e for e in E if okv["配当利回り"][e] and V["配当利回り"][e]==a],ys)
