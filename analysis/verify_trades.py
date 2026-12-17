import sys, json, glob, statistics as st, collections, time
sys.path.insert(0, sys.argv[1])
from payoff import *
tdir=sys.argv[2]
allerr=[]; rate_obs=[]
def pct(v,q): 
    v=sorted(v); return v[min(len(v)-1,int(q*len(v)))] if v else float('nan')
print(f"{'wallet':12s} {'n':>5} {'liq':>4} {'win%':>6} {'hold s p10/med/p90':>22} {'lev med':>7} {'notional$ med':>13} {'PnL$':>11} {'vol$M':>8} {'bps/vol':>8} {'|move| med bps W/L':>19} {'fit err max$':>12}")
for fn in sorted(glob.glob(tdir+"/trades_*.json")):
    items=json.load(open(fn)); w=fn.split("trades_")[1][:10]
    if not items: continue
    holds=[]; pnl=0; vol=0; wins=0; n=0; liq=0; levs=[]; nots=[]; mw=[]; ml=[]; errs=[]
    for x in items:
        inst=x["instrumentId"]; ps=float(x["priceScaleRaw"]); e=float(x["entryPriceRaw"])/ps; ex=float(x["exitPriceRaw"])/ps
        margin=float(x["marginRaw"])/1e18; lev=x["leverage"]; notional=margin*lev
        adj=float(x["adjustedPnlRaw"])/1e18; fee=float(x["userPaidFeeRaw"])/1e18
        d=1 if x["isLong"] else -1
        mv=d*(ex-e)/e
        n+=1; pnl+=adj; vol+=notional; holds.append((x["timestampMs"]-x["openedAtMs"])/1000); levs.append(lev); nots.append(notional)
        if x["kind"]=="Liquidated": liq+=1; ml.append(abs(mv)*1e4); continue
        if adj>0: wins+=1; mw.append(mv*1e4)
        elif adj<0: ml.append(-mv*1e4)
        # deadband on the price as documented: exit less favourable by entry/50000
        pred=net_frac(mv,inst)*notional
        pred=max(pred,-margin)
        errs.append(abs(pred-adj)); allerr.append((abs(pred-adj),abs(adj),w,x["positionId"],mv*1e4,pred,adj,fee))
        mb=float(x.get("paperMintBasisRaw") or 0)/1e18; pm=float(x.get("paperMintedRaw") or 0)/1e18
        if mb>0: rate_obs.append((x["timestampMs"],pm/mb))
    print(f"{w:12s} {n:5d} {liq:4d} {wins/max(1,n)*100:6.1f} {pct(holds,.1):6.0f}/{pct(holds,.5):6.0f}/{pct(holds,.9):7.0f} {pct(levs,.5):7.0f} {pct(nots,.5):13.0f} {pnl:11.0f} {vol/1e6:8.1f} {pnl/vol*1e4:8.3f} {pct(mw,.5):8.2f}/{pct(ml,.5):8.2f} {max(errs) if errs else float('nan'):12.4f}")
allerr.sort(reverse=True)
print("\nPayoff-formula check on closed (non-liquidated) trades: n =",len(allerr))
rel=[e/max(1.0,a) for e,a,*_ in allerr]
print(" max abs error $%.6f ; median abs error $%.6f ; max relative error %.2e"%(allerr[0][0], sorted(e for e,*_ in allerr)[len(allerr)//2], max(rel)))
for e,a,w,pid,mv,pred,adj,fee in allerr[:4]: print(f"  worst: wallet {w} pos {pid} move {mv:+.3f} bps predicted {pred:.4f} actual {adj:.4f} userPaidFee {fee:.4f}")
# example winners: show fee field relation
rate_obs.sort()
print("\nObserved PAPER mint rate (paperMinted / mintBasis) over time:")
step=max(1,len(rate_obs)//14)
for t,r in rate_obs[::step]: print("  ",time.strftime("%m-%d %H:%M",time.gmtime(t/1000)),f"{r:7.2f} PAPER/$")
if rate_obs: print("   latest:",time.strftime("%m-%d %H:%M",time.gmtime(rate_obs[-1][0]/1000)),f"{rate_obs[-1][1]:.2f}")
