"""日経平均だけの長期（1965〜）。shock_eval と同じ水準・同じ数え方"""
import numpy as np, pandas as pd, yfinance as yf
d=yf.download("^N225",start="1965-01-01",auto_adjust=True,progress=False)["Close"].squeeze().dropna(); d.index=pd.to_datetime(d.index).tz_localize(None)
r=d.pct_change(); print("期間",d.index[0].date(),d.index[-1].date(),len(d),"1日35%超の飛び",int((r.abs()>.35).sum()))
a=d.values; D=(d/d.rolling(250,min_periods=60).max()-1).values; ma=d.rolling(200).mean().values
L=[-.05,-.10,-.15,-.20,-.25,-.30]; H=[20,60,120,250,500]
def cross(D):
    out=[];hit=set();ep=0
    for i,x in enumerate(D):
        if np.isnan(x): continue
        if x>-.03:
            if hit: ep+=1
            hit=set()
        for l in L:
            if x<=l and l not in hit: hit.add(l); out.append((ep,l,i))
    return out
cr=cross(D); yr=d.index.year.values; pc=lambda x:f"{x*100:+6.1f}"
for nm,lo,hi in(("全期間",1965,2026),("〜1989 上げ相場",1965,1989),("1990〜2008 下げ相場",1990,2008),("2009〜 上げ相場",2009,2026)):
    print("\n■",nm); ok=(yr>=lo)&(yr<=hi)
    print("  いつ買っても"," ".join(f"{h}日{pc(np.nanmean(x))}/勝{np.mean(x>0)*100:3.0f}%" for h in H for x in[np.array([a[i+h]/a[i]-1 for i in np.flatnonzero(ok) if i+h<len(a)])]))
    for l in L:
        I=[i for _,x,i in cr if x==l and ok[i]]
        if not I: continue
        o=[]
        for h in H:
            f=np.array([a[i+h]/a[i]-1 for i in I if i+h<len(a)]); o.append(f"{h}日{pc(f.mean())}/中{pc(np.median(f))}/勝{(f>0).mean()*100:3.0f}%" if len(f) else "-")
        m=[a[i:i+250].min()/a[i]-1 for i in I]; print(f"  {l*100:+.0f}% {len(I):2d}回"," ".join(o),f"| 1年内にさらに 中{pc(np.median(m))} 最悪{pc(min(m))}")
    P={"−10%で全部":[(-.10,1)],"−15%で全部":[(-.15,1)],"−20%で全部":[(-.20,1)],"3等分":[(-.10,1/3),(-.15,1/3),(-.20,1/3)],"2:3:5":[(-.10,.2),(-.15,.3),(-.20,.5)]}
    for k,pl in P.items():
        for hz in(250,500):
            R=[];DD=[]
            for e in sorted({e for e,x,i in cr if x==-.10 and ok[i]}):
                at={x:i for q,x,i in cr if q==e}; i0=at[-.10]; end=i0+hz
                if end>=len(a): continue
                eq=np.ones(hz+1)
                for lv,w in pl:
                    if lv in at and at[lv]<=end: eq[at[lv]-i0:]+=w*(a[at[lv]:end+1]/a[at[lv]]-1)
                R.append(eq[-1]-1);DD.append(eq.min()-1)
            print(f"  資金全体 {k:9s} {hz}日後 平均{pc(np.mean(R))} 中{pc(np.median(R))} 負け{np.mean(np.array(R)<0)*100:3.0f}% 最悪{pc(min(R))} 途中の目減り最悪{pc(min(DD))} n{len(R)}")
print("\n底打ちの確認を待つ場合: −15%に届いたあと、25日線を上抜いた日に買う（同じ回の比較。買値の差と、その後）")
m25=d.rolling(25).mean().values
for l in(-.10,-.15,-.20):
    z=[]
    for e,x,i in cr:
        if x!=l: continue
        j=next((j for j in range(i+1,min(i+250,len(a))) if a[j]>m25[j]),None)
        if j and j+250<len(a): z.append((a[i+120]/a[i]-1,a[j+120]/a[j]-1,a[i:i+250].min()/a[i]-1,a[j:j+250].min()/a[j]-1,j-i,a[j]/a[i]-1,a[i+250]/a[i]-1,a[j+250]/a[j]-1))
    z=np.array(z); print(f"  {l*100:.0f}% n{len(z)} すぐ買う: 120日{pc(z[:,0].mean())} 250日{pc(z[:,6].mean())}/勝{(z[:,6]>0).mean()*100:.0f}% さらに下げ中{pc(np.median(z[:,2]))} 最悪{pc(z[:,2].min())} | 待つ: 120日{pc(z[:,1].mean())} 250日{pc(z[:,7].mean())}/勝{(z[:,7]>0).mean()*100:.0f}% さらに下げ中{pc(np.median(z[:,3]))} 最悪{pc(z[:,3].min())} 待ち{np.median(z[:,4]):.0f}日 買値の差{pc(np.median(z[:,5]))}")
print("\n長期の下げの例（−10%初到達 → 1年内の底・500日後）")
for e,x,i in cr:
    if x==-.10 and yr[i] in range(1990,2009): print("  ",d.index[i].date(),pc(a[i:i+250].min()/a[i]-1),pc(a[i+500]/a[i]-1))
