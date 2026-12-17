import sys, json, time, collections, statistics as st
sys.path.insert(0, sys.argv[1])
from payoff import *
for fn in sys.argv[2:]:
    items=json.load(open(fn)); w=fn.split("trades_")[1][:10]
    T=[]
    for x in items:
        ps=float(x["priceScaleRaw"]); e=float(x["entryPriceRaw"])/ps; ex=float(x["exitPriceRaw"])/ps
        N=float(x["marginRaw"])/1e18*x["leverage"]; d=1 if x["isLong"] else -1
        adj=float(x["adjustedPnlRaw"])/1e18; fee=float(x["userPaidFeeRaw"])/1e18
        T.append(dict(o=x["openedAtMs"]//1000,c=x["timestampMs"]//1000,sym=x["symbol"],d=d,N=N,mv=d*(ex-e)/e*1e4,net=adj-fee,raw=N*d*(ex-e)/e,liq=x["kind"]=="Liquidated",lev=x["leverage"],margin=float(x["marginRaw"])/1e18))
    T.sort(key=lambda t:t["o"])
    n=len(T); pos=sum(1 for t in T if t["net"]>0); zero=sum(1 for t in T if t["net"]==0); neg=n-pos-zero
    gw=sum(t["net"] for t in T if t["net"]>0); gl=-sum(t["net"] for t in T if t["net"]<0)
    raww=sum(t["raw"] for t in T if t["raw"]>0 and not t["liq"]); 
    print(f"\n=== {w}: n {n}  win {pos} / flat {zero} / loss {neg}  (liq {sum(t['liq'] for t in T)})  net wins ${gw:,.0f}  losses ${gl:,.0f}  profit factor {gw/gl if gl else float('inf'):.2f}  net ${gw-gl:,.0f}")
    print(f"    raw gains on winners ${raww:,.0f} -> protocol take (deadband+impact+fee) ${raww-gw:,.0f} = {(raww-gw)/raww*100 if raww else 0:.1f}% of raw gains")
    print("    first open",time.strftime("%m-%d %H:%M:%S",time.gmtime(T[0]["o"])),"last close",time.strftime("%m-%d %H:%M:%S",time.gmtime(max(t['c'] for t in T))), "symbols",dict(collections.Counter(t["sym"] for t in T)),"long share",round(sum(1 for t in T if t["d"]>0)/n,2))
    # clusters: opens within 3s of each other, same symbol+direction
    cl=[]; 
    for t in T:
        if cl and t["o"]-cl[-1][-1]["o"]<=3 and t["sym"]==cl[-1][-1]["sym"] and t["d"]==cl[-1][-1]["d"]: cl[-1].append(t)
        else: cl.append([t])
    cw=sum(1 for c in cl if sum(t["net"] for t in c)>0); cz=sum(1 for c in cl if sum(t["net"] for t in c)==0)
    print(f"    entry clusters (same sym/dir, opens within 3s): {len(cl)}; cluster size median {st.median(len(c) for c in cl)}; clusters net>0: {cw} ({cw/len(cl)*100:.1f}%), flat {cz}")
    mv_w=sorted(t["mv"] for t in T if t["net"]>0); mv_l=sorted(-t["mv"] for t in T if t["net"]<0)
    q=lambda v,p: v[min(len(v)-1,int(p*len(v)))] if v else float('nan')
    print(f"    winner move bps p10/50/90: {q(mv_w,.1):.2f}/{q(mv_w,.5):.2f}/{q(mv_w,.9):.2f} ; loser move bps p10/50/90: {q(mv_l,.1):.2f}/{q(mv_l,.5):.2f}/{q(mv_l,.9):.2f}")
    holds=sorted(t["c"]-t["o"] for t in T)
    print(f"    hold s p10/50/90/max: {q(holds,.1)}/{q(holds,.5)}/{q(holds,.9)}/{holds[-1]} ; notional p50 ${q(sorted(t['N'] for t in T),.5):,.0f} ; margin p50 ${q(sorted(t['margin'] for t in T),.5):,.0f}")
    byh=collections.OrderedDict()
    for t in T:
        k=time.strftime("%m-%d %H",time.gmtime(t["c"])); a=byh.setdefault(k,[0,0.0,0.0]); a[0]+=1; a[1]+=t["net"]; a[2]+=t["N"]
    print("    by close-hour (UTC): "+" | ".join(f"{k}h n{v[0]} ${v[1]:,.0f}" for k,v in byh.items()))
