"""先に決めた検証（結果を見て条件を変えない）
A 指数が 1 年高値から −5/−10/−15/−20/−25/−30% に初めて届いた日からのその後
B 一括と分割の比較  C ショック時にどの銘柄が戻ったか  D 買い候補を全体ショック型と業種安型に分ける  E −10% に届いた理由別のその後"""
import csv, sys, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
from pipeline import analysis as A
P=pd.read_pickle(sys.argv[1]); c,v,cap=P["close"],P["volume"],P["cap"]
c.index=pd.to_datetime(c.index).tz_localize(None); v.index=c.index
W=[r for r in csv.DictReader(open("config/watchlist.csv",encoding="utf-8-sig"))]
rows=[dict(code=r["コード"],name=r["銘柄名"],sector=r["セクター"],memo="") for r in W]
def clean(s):
    """分割の直し忘れなど 1 日 35% を超える指数の飛びをならす"""
    s=s.dropna(); r=s.pct_change(); bad=r.abs()>.35
    if bad.any(): print("飛びを補正",s.name,[(str(d.date()),round(x,2)) for d,x in r[bad].items()]); r[bad]=0
    return (1+r.fillna(0)).cumprod()*100
n225=clean(c["^N225"]); tp=clean(c["1306.T"]).reindex(n225.index).ffill().dropna(); n225=n225.reindex(tp.index)
print("期間",tp.index[0].date(),tp.index[-1].date(),len(tp))
L=[-.05,-.10,-.15,-.20,-.25,-.30]; H=[20,60,120,250]
pc=lambda x:"   -  " if x is None or pd.isna(x) else f"{x*100:+6.1f}"
def dd(s): return s/s.rolling(250,min_periods=60).max()-1
def crossings(s):
    """水準ごとの初到達日。高値から −3% 以内に戻ったら 1 回の下げが終わり"""
    d=dd(s); out=[]; hit=set(); ep=0
    for i,x in enumerate(d.values):
        if np.isnan(x): continue
        if x>-.03:
            if hit: ep+=1
            hit=set()
        for l in L:
            if x<=l and l not in hit: hit.add(l); out.append((ep,l,i))
    return out
def table_A(nm,s):
    a=s.values; cr=crossings(s)
    print(f"\n[A] {nm}: 水準に初めて届いた日の終値で買ったら（%）")
    base={h:a[h:]/a[:-h]-1 for h in H}
    print("  いつ買っても  "," ".join(f"{h}日 平均{pc(base[h].mean())} 勝率{(base[h]>0).mean()*100:3.0f}%" for h in H))
    for l in L:
        I=[i for _,x,i in cr if x==l]
        t=[]
        for h in H:
            f=[a[i+h]/a[i]-1 for i in I if i+h<len(a)]
            t.append(f"{h}日 平均{pc(np.mean(f)) if f else '-'} 真ん中{pc(np.median(f)) if f else '-'} 勝率{np.mean(np.array(f)>0)*100 if f else 0:3.0f}% n{len(f)}")
        m=[a[i:i+250].min()/a[i]-1 for i in I]
        print(f"  {l*100:+.0f}% {len(I)}回 | "," | ".join(t),f"| そこからさらに 真ん中{pc(np.median(m)) if m else '-'} 最悪{pc(min(m)) if m else '-'}")
    if l:
        print("  −10% 以下まで行った下げの一覧（初到達日 / 底 / 60日後 / 250日後 / さらに下げ）")
        for ep,x,i in cr:
            if x==-.10:
                g=lambda h:a[i+h]/a[i]-1 if i+h<len(a) else None
                e=next((j for j in range(i,len(a)) if dd(s).values[j]>-.03),len(a)-1) if False else i+250
                print("   ",s.index[i].date(),"深さ",pc(np.nanmin(dd(s).values[i:min(e,len(a))])),pc(g(60)),pc(g(250)),pc(a[i:i+250].min()/a[i]-1))
    return cr
crT=table_A("TOPIX",tp); crN=table_A("日経平均",n225)
print("\n[A2] 日経だけ −10% 以下（TOPIX は −7% より浅い）の日と、両方 −10% 以下の日。その後の日経（その日から）")
dT,dN=dd(tp),dd(n225)
for nm,m in(("日経だけ",(dN<=-.10)&(dT>-.07)),("両方",(dN<=-.10)&(dT<=-.10)),("平時（両方 −5% 以内）",(dN>-.05)&(dT>-.05))):
    for s2,q in(("日経",n225),("TOPIX",tp)):
        print(" ",nm,int(m.sum()),"日",s2," ".join(f"{h}日{pc((q.shift(-h)/q-1)[m].mean())}/勝{((q.shift(-h)/q-1)[m].dropna()>0).mean()*100:3.0f}%" for h in H))

print("\n[B] TOPIX が −10% に届いてから 250 日後の、用意した資金全体の増減（使わなかった分は現金のまま）")
plans={"−10%で全部":[(-.10,1)],"−10/−15/−20で3等分":[(-.10,1/3),(-.15,1/3),(-.20,1/3)],"−10/−15/−20で2:3:5":[(-.10,.2),(-.15,.3),(-.20,.5)],"−15%で全部":[(-.15,1)],"−20%で全部":[(-.20,1)]}
for nm,s in(("TOPIX",tp),("日経平均",n225)):
    a=s.values; cr=crossings(s); eps=sorted({e for e,x,i in cr if x==-.10}); res={}
    for k,pl in plans.items():
        R=[];DD=[];U=[]
        for e in eps:
            at={x:i for q,x,i in cr if q==e}; i0=at[-.10]; end=min(i0+250,len(a)-1)
            if end-i0<120: continue
            eq=np.ones(end-i0+1); used=0
            for lv,wt in pl:
                if lv in at and at[lv]<=end: j=at[lv]-i0; eq[j:]+=wt*(a[at[lv]:end+1]/a[at[lv]]-1); used+=wt
            R.append(eq[-1]-1);DD.append(eq.min()-1);U.append(used)
        print(f"  {nm} {k:20s} 平均{pc(np.mean(R))} 真ん中{pc(np.median(R))} 最悪{pc(min(R))} 途中の最大の目減り{pc(min(DD))} 平均で使った資金{np.mean(U)*100:4.0f}% n{len(R)}")

# 銘柄
closes={r["code"]+".T":c[r["code"]+".T"].dropna() for r in rows if r["code"]+".T" in c}
panel=A.Panel.build(rows,closes,tp); px=panel.px; idx=px.index; X=px.values; cols=list(px.columns)
rel=lambda i,h:(X[i+h]/X[i]-1) if i+h<len(X) else np.full(X.shape[1],np.nan)
turn=(px*v[cols].reindex(idx)).rolling(60,min_periods=30).median().values
def pan(n): lo=max(0,n-320); return A.Panel(px.iloc[lo:n],panel.rets.iloc[lo:n],tp.iloc[lo:n],panel.mret.iloc[lo:n])
print("\n[C] TOPIX が −10/−15/−20% に初めて届いた日の銘柄の組み分け。その後の、監視銘柄の平均との差（%）")
G={}
for e,l,i in crT:
    if l not in(-.10,-.15,-.20) or i<260: continue
    st={s["code"]+".T":s for s in A.analyze(rows,None,None,panel=pan(i+1),light=True)["stocks"]}
    tr=turn[i]; ok=~np.isnan(tr); q=np.nanquantile(tr,[1/3,2/3]); ma=np.nanmean(X[i-199:i+1],axis=0); hi=np.nanmax(X[i-249:i+1],axis=0)
    for h in(20,60,120,250):
        f=rel(i,h); avg=np.nanmean(f)
        for j,t in enumerate(cols):
            if np.isnan(f[j]) or t not in st: continue
            s=st[t]; d=s["dec"]["60"]
            g=["売買代金 上位1/3" if tr[j]>=q[1] else "売買代金 下位1/3" if tr[j]<q[0] else "売買代金 中1/3"] if ok[j] else []
            g+=["β 1.2以上" if s["beta"]>=1.2 else "β 0.8未満" if s["beta"]<.8 else "β 中"]
            if d: g+=["60日の個別 −10%以下" if d["i"]<=-.10 else "60日の個別 +5%以上" if d["i"]>=.05 else "60日の個別 ふつう"]
            dr=X[i,j]/hi[j]-1; g+=["高値から −35%以下" if dr<=-.35 else "高値から −15%より浅い" if dr>-.15 else "高値から 中"]
            for k in g: G.setdefault((k,h),{}).setdefault(i,[]).append(f[j]-avg)
for k in dict.fromkeys(k for k,_ in G):
    print(f"  {k:22s}"," ".join(f"{h}日 {pc(np.mean([np.mean(x) for x in G[(k,h)].values()]))} (＋の回 {sum(np.mean(x)>0 for x in G[(k,h)].values())}/{len(G[(k,h)])})" for h in(20,60,120,250) if (k,h) in G))

print("\n[D] 買い候補が新しく出た日から。TOPIX との差と、株価そのもの（%）。日ごとに均した平均",flush=True)
prev={}; ev=[]; lab=np.full(X.shape,"",dtype=object)
ci={t.removesuffix(".T"):j for j,t in enumerate(cols)}
for n in range(262,len(idx)+1):
    res=A.analyze(rows,None,None,prev_labels=prev,panel=pan(n),light=True)["stocks"]; now={}
    for s in res:
        l=s["signal"]["label"]; now[s["code"]]=l; lab[n-1,ci[s["code"]]]=l
        if l=="buy" and prev.get(s["code"])!="buy": ev.append((n-1,ci[s["code"]],s["dec"]["20"]["m"],s["dec"]["20"]["s"],bool(s["signal"].get("strict"))))
    prev=now
T=tp.values; dTv=dT.values
def show(nm,E):
    o=[]
    for h in(10,20,60):
        by={}
        for i,j,*_ in E:
            if i+h<len(X) and not np.isnan(X[i+h,j]): by.setdefault(i,[]).append((X[i+h,j]/X[i,j]-1,T[i+h]/T[i]-1))
        r=[a-b for x in by.values() for a,b in x]; ab=[a for x in by.values() for a,b in x]
        dr=[np.mean([a-b for a,b in x]) for x in by.values()]
        o.append(f"{h}日 差{pc(np.mean(r)) if r else '-'} (日ごと{pc(np.mean(dr)) if dr else '-'}) 勝{np.mean(np.array(r)>0)*100 if r else 0:3.0f}% 株価{pc(np.mean(ab)) if ab else '-'} n{len(r)}")
    print(f"  {nm:26s}"," | ".join(o))
allE=[(i,j) for i in range(262,len(X),5) for j in range(X.shape[1]) if not np.isnan(X[i,j])]
show("全銘柄（5日おき）",allE); show("買い候補 全部",ev)
show("全体ショック型(市場≦−3%)",[e for e in ev if e[2]<=-.03]); show("業種安型(市場>−1%)",[e for e in ev if e[2]>-.01]); show("中間",[e for e in ev if -.03<e[2]<=-.01])
for a,b,nm in((0,-.05,"TOPIX −5%以内"),(-.05,-.10,"−5〜−10%"),(-.10,-.15,"−10〜−15%"),(-.15,-.20,"−15〜−20%"),(-.20,-1,"−20%より下")):
    m=lambda i:b<dTv[i]<=a
    show("買い候補 "+nm,[e for e in ev if m(e[0])]); show("  同じ日の全銘柄",[e for e in allE if m(e[0])])
show("厳選",[e for e in ev if e[4]]); show("厳選かつ全体ショック型",[e for e in ev if e[4] and e[2]<=-.03]); show("厳選かつ業種安型",[e for e in ev if e[4] and e[2]>-.01])

print("\n[E] 毎月 1 回どの銘柄も買ったとして、120 日以内に初めて −10%（−20%）に届いた日の理由別。その後（%）")
B=np.array([[np.nan]*X.shape[1]]*0)
rets=panel.rets.values; mr=panel.mret.values
ma200=px.rolling(200,min_periods=150).mean().values
for stop in(-.10,-.20):
    R={}
    seen=set()
    for i0 in range(262,len(X)-1,20):
        for j in range(X.shape[1]):
            p0=X[i0,j]
            if np.isnan(p0): continue
            seg=X[i0+1:i0+121,j]/p0-1; hit=np.flatnonzero(seg<=stop)
            if not len(hit): continue
            i=i0+1+hit[0]
            if (i,j) in seen: continue
            seen.add((i,j))
            b=A.beta(rets[i0-249:i0+1,j],mr[i0-249:i0+1]); mk=b*(T[i]/T[i0]-1); own=X[i,j]/p0-1
            sh=mk/own
            g=["全体下げが主因(半分以上)" if sh>=.5 else "全体はほぼ無関係(2割未満)" if sh<.2 else "その中間"]
            g+=["アプリの判定が要注意" if lab[i,j]=="caution" else "アプリの判定が要注意でない"]
            tb=X[i,j]<ma200[i,j] and ma200[i,j]<ma200[i-20,j]
            g+=["200日線の下+線も下向き" if tb else "200日線は崩れていない"]
            if sh>=.5: g+=["全体が主因+200日線崩れ" if tb else "全体が主因+崩れなし"]
            elif sh<.2: g+=["全体無関係+200日線崩れ" if tb else "全体無関係+崩れなし"]
            g+=["全部"]
            for k in g: R.setdefault(k,[]).append((i,j))
    print(f" {stop*100:.0f}% に届いたあと")
    for k,E in sorted(R.items()):
        o=[]
        for h in(20,60,120):
            z=[(X[i+h,j]/X[i,j]-1,T[i+h]/T[i]-1) for i,j in E if i+h<len(X) and not np.isnan(X[i+h,j])]
            a=np.array(z); o.append(f"{h}日 株価{pc(a[:,0].mean())} 勝{(a[:,0]>0).mean()*100:3.0f}% さらに−10%以下{(a[:,0]<=-.1).mean()*100:3.0f}% TOPIX差{pc((a[:,0]-a[:,1]).mean())}")
        print(f"  {k:24s} n{len(E):5d}"," | ".join(o))
    print("   年代別（60日後。日ごとに均した株価 / TOPIX との差）")
    yr=idx.year.values
    for k in("全体下げが主因(半分以上)","全体はほぼ無関係(2割未満)","アプリの判定が要注意","200日線の下+線も下向き","200日線は崩れていない"):
        o=[]
        for lo,hi in((2005,2009),(2010,2012),(2013,2017),(2018,2020),(2021,2023),(2024,2026)):
            by={}
            for i,j in R.get(k,[]):
                if lo<=yr[i]<=hi and i+60<len(X) and not np.isnan(X[i+60,j]): by.setdefault(i,[]).append((X[i+60,j]/X[i,j]-1,T[i+60]/T[i]-1))
            d=[np.mean(np.array(x),axis=0) for x in by.values()]
            o.append(f"{lo}-{hi%100:02d} {pc(np.mean([x[0] for x in d]))}/{pc(np.mean([x[0]-x[1] for x in d]))} (日{len(d)})" if d else f"{lo}- なし")
        print("   ",k," ".join(o))
print("\n[D2] 年代別 20日後の TOPIX との差（日ごとに均す）")
yr=idx.year.values
for nm,E in(("買い候補",ev),("全体ショック型",[e for e in ev if e[2]<=-.03]),("業種安型",[e for e in ev if e[2]>-.01]),("厳選",[e for e in ev if e[4]])):
    o=[]
    for lo,hi in((2005,2009),(2010,2012),(2013,2017),(2018,2020),(2021,2023),(2024,2026)):
        by={}
        for i,j,*_ in E:
            if lo<=yr[i]<=hi and i+20<len(X) and not np.isnan(X[i+20,j]): by.setdefault(i,[]).append(X[i+20,j]/X[i,j]-T[i+20]/T[i])
        o.append(f"{lo}-{hi%100:02d} {pc(np.mean([np.mean(x) for x in by.values()]))} (日{len(by)})" if by else "なし")
    print(" ",nm," ".join(o))
