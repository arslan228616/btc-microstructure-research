import sys, json, math, statistics as st, itertools
sys.path.insert(0, sys.argv[1])
from payoff import PARAMS, scale
ser=json.load(open(sys.argv[2])); t0=ser[0][0]//1000; n=ser[-1][0]//1000-t0+1
mp=[None]*n
for t,p in ser: mp[t//1000-t0]=p
for i in range(1,n):
    if mp[i] is None: mp[i]=mp[i-1]
mid=[math.floor(p)+0.5 for p in mp]; fr=[p-math.floor(p) for p in mp]
P=PARAMS[0]
def net_usd_per_1(entry, exit_, d):
    """exact contract-like payoff per $1 notional (pre-verified variant E), after 2% win fee"""
    eR=round(entry*10); xR=round(exit_*10); fav=d*(xR-eR)
    if fav<=0: return fav/eR
    m=fav-eR//50000
    if m<=0: return 0.0
    mv=m/eR
    return mv*scale(mv,P)*0.98
def run(lo,hi,thr,mom,flip,tmax,L,use_mom_window=8):
    i=max(lo,use_mom_window); res=[]
    while i<hi-L-2:
        s=0
        if fr[i]>thr and mid[i]-mid[i-use_mom_window]>=mom: s=1
        elif fr[i]<1-thr and mid[i-use_mom_window]-mid[i]>=mom: s=-1
        if s==0: i+=1; continue
        e=i+L; entry=mid[e]; j=e
        while j<hi-L-1:
            if s*(fr[j]-0.5)<-flip or (j-e)>=tmax: break
            j+=1
        x=j+L
        if x>=hi: break
        exit_=mid[x]
        res.append((net_usd_per_1(entry,exit_,s)*1e4, s*(exit_-entry)/entry*1e4, x-e))
        i=x+1
    return res
def summ(res):
    if len(res)<5: return None
    net=[r[0] for r in res]; raw=[r[1] for r in res]
    return dict(n=len(res),net=st.mean(net),raw=st.mean(raw),t=st.mean(net)/(st.pstdev(net)/math.sqrt(len(net))) if st.pstdev(net)>0 else 0,
                win=sum(1 for x in net if x>0)/len(net),flat=sum(1 for x in raw if x==0)/len(net),hold=st.median(r[2] for r in res),tot=sum(net))
half=n//2
grid=list(itertools.product((0.8,0.9,0.95),(0,1,2),(0.2,0.35),(30,90,300)))
for L in (1,2,3):
    best=None
    for thr,mom,flip,tmax in grid:
        a=summ(run(0,half,thr,mom,flip,tmax,L))
        if a and a["n"]>=30 and (best is None or a["net"]>best[0]["net"]): best=(a,(thr,mom,flip,tmax))
    a,pars=best; b=summ(run(half,n,*pars,L))
    print(f"L={L}s best-on-train params thr={pars[0]} mom>={pars[1]} ticks flip<{-pars[2]} tmax={pars[3]}s")
    for nm,r in (("train",a),("test ",b)):
        if r: print(f"   {nm}: trades {r['n']:4d} net {r['net']:+.4f} bps/notional (t={r['t']:+.2f}) raw {r['raw']:+.4f} win {r['win']*100:4.1f}% flat {r['flat']*100:4.1f}% hold med {r['hold']:.0f}s  sum net {r['tot']:+.2f} bps")
    # robustness: share of grid with positive net on test
    pos=0; tot=0; nets=[]
    for g in grid:
        r=summ(run(half,n,*g,L))
        if r and r["n"]>=30: tot+=1; pos+=r["net"]>0; nets.append(r["net"])
    print(f"   all {tot} grid configs on TEST half: {pos} positive; median net {st.median(nets):+.4f} bps; min {min(nets):+.4f} max {max(nets):+.4f}")
    pos=0; tot=0; nets=[]
    for g in grid:
        r=summ(run(0,half,*g,L))
        if r and r["n"]>=30: tot+=1; pos+=r["net"]>0; nets.append(r["net"])
    print(f"   all {tot} grid configs on TRAIN half: {pos} positive; median net {st.median(nets):+.4f} bps; min {min(nets):+.4f} max {max(nets):+.4f}")
