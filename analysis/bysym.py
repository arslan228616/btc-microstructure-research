import sys, json, glob, math, statistics as st, time
sys.path.insert(0, sys.argv[1])
print(f"{'wallet':11s} {'sym':4s} {'n':>5} {'win/flat/loss %':>17} {'hold med s':>10} {'notional med':>12} {'raw $':>10} {'net $':>10} {'take %':>7} {'net bps/notional':>16} {'t(net, clustered)':>17} {'active (UTC)':>24}")
agg={}
for fn in sorted(glob.glob(sys.argv[2]+"/trades_*.json")):
    items=json.load(open(fn)); w=fn.split("trades_")[1][:10]
    for sym in ("BTC","ETH"):
        T=[]
        for x in items:
            if x["symbol"]!=sym: continue
            ps=float(x["priceScaleRaw"]); e=float(x["entryPriceRaw"])/ps; ex=float(x["exitPriceRaw"])/ps
            N=float(x["marginRaw"])/1e18*x["leverage"]; d=1 if x["isLong"] else -1
            adj=float(x["adjustedPnlRaw"])/1e18; fee=float(x["userPaidFeeRaw"])/1e18
            raw=N*d*(ex-e)/e if x["kind"]!="Liquidated" else adj
            T.append((x["openedAtMs"]//1000, x["timestampMs"]//1000, N, raw, adj-fee, d))
        if len(T)<30: continue
        T.sort()
        n=len(T); win=sum(1 for t in T if t[4]>0); flat=sum(1 for t in T if t[4]==0)
        raw=sum(t[3] for t in T); net=sum(t[4] for t in T); vol=sum(t[2] for t in T)
        rawg=sum(t[3] for t in T if t[3]>0); netg=sum(t[4] for t in T if t[4]>0)
        # cluster by open within 3s & same dir
        cl=[]; 
        for t in T:
            if cl and t[0]-cl[-1][0]<=3 and t[5]==cl[-1][1]: cl[-1][2]+=t[4]; cl[-1][0]=t[0]
            else: cl.append([t[0],t[5],t[4]])
        cp=[c[2] for c in cl]; tstat=(st.mean(cp)/(st.pstdev(cp)/math.sqrt(len(cp)))) if len(cp)>2 and st.pstdev(cp)>0 else float('nan')
        holds=sorted(t[1]-t[0] for t in T)
        print(f"{w:11s} {sym:4s} {n:5d} {win/n*100:5.1f}/{flat/n*100:5.1f}/{(n-win-flat)/n*100:5.1f} {holds[n//2]:10.0f} {sorted(t[2] for t in T)[n//2]:12.0f} {raw:10.0f} {net:10.0f} {(rawg-netg)/rawg*100 if rawg else 0:7.1f} {net/vol*1e4:16.4f} {tstat:17.2f} {time.strftime('%m-%d %H:%M',time.gmtime(T[0][0]))}..{time.strftime('%m-%d %H:%M',time.gmtime(T[-1][1]))}")
        a=agg.setdefault(sym,[0,0.0,0.0,0.0]); a[0]+=n; a[1]+=raw; a[2]+=net; a[3]+=vol
for sym,a in agg.items(): print(f"TOTAL {sym}: trades {a[0]}, raw ${a[1]:,.0f}, net ${a[2]:,.0f}, volume ${a[3]/1e6:,.1f}M, raw {a[1]/a[3]*1e4:.4f} bps, net {a[2]/a[3]*1e4:.4f} bps of notional")
