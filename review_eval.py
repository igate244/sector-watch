"""指摘の検証: β調整・120銘柄平均との差・翌営業日の寄りで買う・独立した時期の数・割高を外す効果・重なり"""
import re
src=open("value_eval.py").read()
src=src.replace('adj,raw,dv=[],[],[]','adj,raw,dv,op=[],[],[],[]').replace('adj.append(dl(b,auto_adjust=True)["Close"])','_d=dl(b,auto_adjust=True); adj.append(_d["Close"]); op.append(_d["Open"])').replace('adj,raw,dv=f(adj),f(raw),f(dv)','adj,raw,dv,op=f(adj),f(raw),f(dv),f(op)').replace('s["dec"]["20"]["m"])','s["dec"]["20"]["m"],s["beta"])')
exec(src[:src.index('H=(10,20,60,120,250)')])
O=op[cols].reindex(idx).values; yr=idx.year.values; mo=np.array([f"{d:%Y-%m}" for d in idx]); pc=lambda x:f"{x*100:+5.1f}"
beta=np.full(X.shape,np.nan); R=P.rets.values; M=P.mret.values
for i in range(262,len(X),5):
    m=M[i-249:i+1]
    for j in range(X.shape[1]): beta[i:i+5,j]=A.beta(R[i-249:i+1,j],m)
def stat(nm,E):
    print(f"  {nm}  {len(E)}件")
    for h in(10,20,60):
        Z=[]
        for i,j in E:
            if i+h>=len(X) or np.isnan(X[i+h,j]) or np.isnan(O[i+1,j]) or O[i+1,j]<=0: continue
            r=X[i+h,j]/X[i,j]-1; t=Tm[i+h]/Tm[i]-1
            Z.append((r-t, r-np.nanmean(X[i+h]/X[i]-1), r-beta[i,j]*t, X[i+h,j]/O[i+1,j]-1-np.nanmean((X[i+h]/O[i+1])[O[i+1]>0]-1), i))
        if len(Z)<5: continue
        z=pd.DataFrame(Z,columns=["TOPIX","avg","beta","open","i"]); g=z.groupby(mo[z.i.astype(int)])[["TOPIX","avg","beta","open"]].mean()
        se=g.std()/np.sqrt(len(g)); top=z.groupby(mo[z.i.astype(int)]).size().nlargest(3)
        w=z[~pd.Series(mo[z.i.astype(int)]).isin(top.index).values]
        print(f"   {h}日 TOPIX差{pc(z.TOPIX.mean())} 平均との差{pc(z.avg.mean())}(中央{pc(z.avg.median())} 勝{(z.avg>0).mean()*100:.0f}%) β調整{pc(z.beta.mean())} 翌寄り買い・平均との差{pc(z.open.mean())} | 月ごとに均す: 平均との差{pc(g.avg.mean())}±{se.avg*200:.1f} β調整{pc(g.beta.mean())}±{se.beta*200:.1f} 月数{len(g)} プラスの月{(g.avg>0).mean()*100:.0f}% | 多い3ヶ月{dict(top)} を除く: 平均との差{pc(w.avg.mean())} β調整{pc(w.beta.mean())}")
buy=list(lab); st=[e for e in buy if lab[e][0]]
stat("買い候補",buy); stat("買い候補 市場型",[e for e in buy if lab[e][1]<=-.03]); stat("買い候補 業種型",[e for e in buy if lab[e][1]>-.01])
stat("厳選 市場型",[e for e in st if lab[e][1]<=-.03]); stat("厳選 業種型",[e for e in st if lab[e][1]>-.01])
for a,b in((2010,2016),(2017,2021),(2022,2026)): stat(f"厳選 市場型 {a}-{b}",[e for e in st if lab[e][1]<=-.03 and a<=yr[e[0]]<=b])
z=V["3つのうち2つ以上"]; ok=okv["3つのうち2つ以上"]; B=[e for e in buy if ok[e]]
print("2022年以降（割安・割高）"); stat("買い候補",B); stat("割高を外した買い候補",[e for e in B if z[e]!=-1]); stat("割高だけ",[e for e in B if z[e]==-1]); stat("割安だけ",[e for e in B if z[e]==1])
mk=[e for e in B if lab[e][1]<=-.03]; stat("市場型",mk); stat("市場型×割安",[e for e in mk if z[e]==1]); stat("市場型×割高",[e for e in mk if z[e]==-1])
y=V["配当利回り"]; oy=okv["配当利回り"]; stat("2010年〜 低利回りを外した買い候補",[e for e in buy if oy[e] and y[e]!=-1]); stat("2010年〜 低利回りだけ",[e for e in buy if oy[e] and y[e]==-1])
