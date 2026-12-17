import sys, json, glob, math, statistics as st, collections
ser=json.load(open(sys.argv[1])); t0=ser[0][0]//1000; n=ser[-1][0]//1000-t0+1
mp=[None]*n
for t,p in ser: mp[t//1000-t0]=p
for i in range(1,n):
    if mp[i] is None: mp[i]=mp[i-1]
mid=[math.floor(p)+0.5 for p in mp]; fr=[p-math.floor(p) for p in mp]
E=[]; X=[]
for fn in sorted(glob.glob(sys.argv[2]+"/trades_*.json")):
    w=fn.split("trades_")[1][:10]
    for x in json.load(open(fn)):
        if x["symbol"]!="BTC": continue
        o=x["openedAtMs"]//1000-t0; c=x["timestampMs"]//1000-t0
        e=float(x["entryPriceRaw"])/10; ex=float(x["exitPriceRaw"])/10; d=1 if x["isLong"] else -1
        if 5<=o<n-65: E.append((w,o,e,d,x))
        if 5<=c<n-5 and x["kind"]=="PositionClosed": X.append((w,c,ex,d,x))
print("BTC opens inside 1s-series window:",len(E),"closes:",len(X))
for name,arr in (("entry",E),("exit",X)):
    print(f" {name} price vs reconstructed mid at second t+k (share exact match / mean abs diff in ticks):")
    for k in (-3,-2,-1,0,1,2):
        diffs=[abs(p-mid[t+k]) for _,t,p,_,_ in arr]
        print(f"   k={k:+d}: exact {sum(1 for x in diffs if x==0)/len(diffs):.3f}  mean|diff| {st.mean(diffs):.3f}")
print("\n Signed top-of-book imbalance (d*(frac-0.5), range -0.5..0.5) before OPEN, by wallet:")
byw=collections.defaultdict(list)
for w,t,p,d,x in E: byw[w].append((t,d))
print(f" {'wallet':11s} {'n':>4} "+" ".join(f"{'imb t'+str(k):>9}" for k in (-4,-3,-2,-1,0))+"   share(imb>0.3 @t-2)   signed mid move (ticks) t-10→t-2 | t→t+10 | t→t+30 | t→t+60")
for w,v in byw.items():
    if len(v)<20: continue
    row=[st.mean(d*(fr[t+k]-0.5) for t,d in v) for k in (-4,-3,-2,-1,0)]
    sh=sum(1 for t,d in v if d*(fr[t-2]-0.5)>0.3)/len(v)
    pre=st.mean(d*(mid[t-2]-mid[t-10]) for t,d in v); f10=st.mean(d*(mid[t+10]-mid[t]) for t,d in v); f30=st.mean(d*(mid[t+30]-mid[t]) for t,d in v); f60=st.mean(d*(mid[t+60]-mid[t]) for t,d in v)
    print(f" {w:11s} {len(v):4d} "+" ".join(f"{x:9.3f}" for x in row)+f"   {sh:8.2f}              {pre:7.2f} | {f10:6.2f} | {f30:6.2f} | {f60:6.2f}")
print("\n Signed imbalance before CLOSE (positive = book still favours the position), split by outcome:")
for label,cond in (("flat (PnL=0)",lambda x:int(x["adjustedPnlRaw"])==0),("win",lambda x:int(x["adjustedPnlRaw"])>0),("loss",lambda x:int(x["adjustedPnlRaw"])<0)):
    v=[(t,d) for _,t,_,d,x in X if cond(x)]
    if len(v)<5: continue
    print(f"  {label:13s} n {len(v):4d}  imb@t-3 {st.mean(d*(fr[t-3]-0.5) for t,d in v):6.3f}  imb@t-2 {st.mean(d*(fr[t-2]-0.5) for t,d in v):6.3f}  imb@t-1 {st.mean(d*(fr[t-1]-0.5) for t,d in v):6.3f} ; signed mid move after close t→t+5: {st.mean(d*(mid[t+5]-mid[t]) for t,d in v):6.2f} ticks")
