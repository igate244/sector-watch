"""条件を固定する前の、1 回だけの確認。買いは翌営業日の寄り、比べる相手は同じ買い方の 120 銘柄平均"""
src=open("review_eval.py").read(); src=src[:src.index('def stat(')]
src=src.replace("exec(src[:src.index('H=(10,20,60,120,250)')])","exec(src[:src.index('H=(10,20,60,120,250)')].replace('now[s[\"code\"]]=l','now[s[\"code\"]]=l; DAY.setdefault(m-1,{})[ci[s[\"code\"]]]=(l,s[\"dec\"][\"20\"],s[\"dec\"][\"5\"])'))")
DAY={}; exec(src)
print("EV 日数",len(DAY)); hs=(10,20,60); ds=sorted(DAY)
def new(r20=-.10,r5=-.03,m=-.03,buyday=False):
    out=[];prev=set();pb=set()
    for i in ds:
        now=set();b=set()
        for j,(l,a,c) in DAY[i].items():
            if l!="buy": continue
            b.add(j)
            if a and c and a["r"]<=r20 and c["r"]<=r5 and a["m"]<=m: now.add(j)
        out+=[(i,j) for j in (now-pb if buyday else now-prev)]; prev=now; pb=b
    return out
def val(E,h):
    Z=[]
    for i,j in E:
        if i+h>=len(X) or not O[i+1,j]>0 or np.isnan(X[i+h,j]): continue
        u=X[i+h]/np.where(O[i+1]>0,O[i+1],np.nan)-1; Z.append((i,X[i+h,j]/O[i+1,j]-1,X[i+h,j]/O[i+1,j]-1-np.nanmean(u)))
    return np.array(Z)
def events(E):
    ev=[];last=-999
    for i in sorted({i for i,_ in E}):
        if i-last>20: ev.append([i,i])
        ev[-1][1]=i; last=i
    return ev
def line(nm,E):
    ev=events(E); o=[]
    for h in hs:
        z=val(E,h)
        g=[(z[(z[:,0]>=a)&(z[:,0]<=b)]) for a,b in ev]; g=[x for x in g if len(x)]; m=np.array([x[:,2].mean() for x in g]); t=np.array([x[:,1].mean() for x in g]); n=np.array([len(x) for x in g]); s=np.array([x[:,2].sum() for x in g])
        loo=[(s.sum()-s[k])/(n.sum()-n[k]) for k in range(len(g))]
        o.append(f"{h}日 株価{pc(z[:,1].mean())} 上昇{(z[:,1]>0).mean()*100:.0f}% 差{pc(z[:,2].mean())} | 急落ごと: 株価{pc(t.mean())} 上昇{(t>0).mean()*100:.0f}% 差{pc(m.mean())}±{m.std(ddof=1)/np.sqrt(len(m))*200:.1f} 差プラス{(m>0).mean()*100:.0f}% 1回抜いた差の幅{pc(min(loo))}〜{pc(max(loo))}")
    print("EV",nm,len(E),"件 急落",len(ev),"回"); [print("EV    ",x) for x in o]
line("買い候補になった日に条件を満たす(前の数え方)",new(buyday=True)); B=new(); line("★本命になった日(固定する案)",B)
for a,b in((2010,2014),(2015,2019),(2020,2023),(2024,2026)): line(f"  {a}-{b}",[e for e in B if a<=yr[e[0]]<=b])
print("EV 条件をずらす（差: 10/20/60日）")
for r in(-.08,-.10,-.12):
    for f5 in(-.01,-.03,-.05):
        for m_ in(-.02,-.03,-.05):
            E=new(r,f5,m_); print("EV  ",r,f5,m_,len(E),*[pc(val(E,h)[:,2].mean()) for h in hs],"株価",*[pc(val(E,h)[:,1].mean()) for h in hs])
print("EV 買い方: 急落ごとに、最初に本命が出た日から20営業日ぶん持つ。均等買い")
ev=events(B); T1=t.reindex(idx).values
def port(day,js,h):
    k=[j for j in js if O[day+1,j]>0 and not np.isnan(X[day+h,j])]; return np.mean([X[day+h,j]/O[day+1,j]-1 for j in k]) if k else np.nan
R=[]
rng=np.random.default_rng(0)
for a,b in ev:
    if a+35>=len(X): continue
    f=[j for i,j in B if i==a]; act=lambda d:[j for i,j in B if a<=i<=d and i>d-5] or f
    one=port(a,f,20); three=np.nanmean([port(a+k,act(a+k),20) for k in(0,5,10)]); etf=T1[a+20]/T1[a]-1; etf3=np.mean([T1[a+k+20]/T1[a+k]-1 for k in(0,5,10)]); al=port(a,range(X.shape[1]),20)
    R.append((yr[a],one,three,etf,etf3,al,len(f)))
q=np.array(R,float)
for k,nm in((1,"初日に全部"),(2,"5日おき3回"),(3,"TOPIX 初日"),(4,"TOPIX 3回"),(5,"120銘柄 初日")): print("EV  ",nm,"平均",pc(np.nanmean(q[:,k])),"中央",pc(np.nanmedian(q[:,k])),"上昇",round(np.nanmean(q[:,k]>0)*100),"最悪",pc(np.nanmin(q[:,k])),"下位1割",pc(np.nanquantile(q[:,k],.1)),"n",len(q))
print("EV 急落の一覧",' '.join(f"{idx[a]:%Y-%m-%d}〜{idx[b]:%m-%d}({sum(a<=i<=b for i,_ in B)})" for a,b in ev))
print("EV 出た日数",len({i for i,_ in B}),"/",len(ds))
