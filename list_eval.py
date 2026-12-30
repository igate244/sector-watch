"""本命（厳選かつ市場型）が過去にどう出たか"""
src=open("review_eval.py").read(); exec(src[:src.index('def stat(')])
nm={r["code"]+".T":r["name"] for r in rows}
E=[e for e in lab if lab[e][0] and lab[e][1]<=-.03]; Z=[]
for i,j in E:
    g=lambda h:(X[i+h,j]/X[i,j]-1, X[i+h,j]/X[i,j]-np.nanmean(X[i+h]/X[i])) if i+h<len(X) else (np.nan,np.nan)
    r20=X[i,j]/X[i-20,j]-1; a,b,c=g(10),g(20),g(60)
    Z.append(dict(day=idx[i],name=nm[cols[j]],r20=r20,m=lab[(i,j)][1],f10=a[0],f20=b[0],d20=b[1],f60=c[0],d60=c[1]))
z=pd.DataFrame(Z).sort_values("day"); z["mo"]=z.day.dt.strftime("%Y-%m"); z["yr"]=z.day.dt.year
p=lambda v:"  -  " if pd.isna(v) else f"{v*100:+.1f}"
print("LIST 総数",len(z),"出た日",z.day.nunique(),"営業日",len(idx)-262,"出た月",z.mo.nunique(),"全月",len(set(mo[262:])))
print("LIST 年別"); 
for y,g in z.groupby("yr"): print("LIST ",y,len(g),"件 日",g.day.nunique(),"月",g.mo.nunique(),"20日",p(g.f20.mean()),"勝(値上がり)",round((g.f20.dropna()>0).mean()*100),"平均差",p(g.d20.mean()),"60日",p(g.f60.mean()))
print("LIST 多い月")
for m,g in sorted(z.groupby("mo"),key=lambda x:-len(x[1]))[:14]: print("LIST ",m,len(g),"20日",p(g.f20.mean()),"上がった",round((g.f20>0).mean()*100),"差",p(g.d20.mean()),"60日",p(g.f60.mean()),"差",p(g.d60.mean()))
print("LIST 2024年〜の月")
for m,g in z[z.yr>=2024].groupby("mo"): print("LIST ",m,len(g),"20日",p(g.f20.mean()),"差",p(g.d20.mean()),"|",' / '.join(f"{r.day:%m/%d}{r['name']}({p(r.r20)}→{p(r.f20)},60日{p(r.f60)})" for _,r in g.head(60 if len(g)<=12 else 14).iterrows()))
q=z.dropna(subset=["f20"]); print("LIST 分布 値上がり",round((q.f20>0).mean()*100),"平均",p(q.f20.mean()),"中央",p(q.f20.median()),"10%",p(q.f20.quantile(.1)),"90%",p(q.f20.quantile(.9)),"-10%以下",round((q.f20<=-.1).mean()*100),"+10%以上",round((q.f20>=.1).mean()*100))
r=q[q.yr>=2020]; print("LIST 2020〜良い",' / '.join(f"{a.day:%Y-%m-%d}{a['name']}{p(a.f20)}" for _,a in r.nlargest(10,"f20").iterrows())); print("LIST 2020〜悪い",' / '.join(f"{a.day:%Y-%m-%d}{a['name']}{p(a.f20)}" for _,a in r.nsmallest(10,"f20").iterrows()))
