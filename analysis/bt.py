import sys, json, math, statistics as st, random
sys.path.insert(0, sys.argv[1])
from payoff import *
ser=json.load(open(sys.argv[2]))
t0=ser[0][0]; n=(ser[-1][0]-t0)//1000+1
mp=[None]*n
for t,p in ser: mp[(t-t0)//1000]=p
# forward fill
for i in range(1,n):
    if mp[i] is None: mp[i]=mp[i-1]
bid=[math.floor(p) for p in mp]; mid=[b+0.5 for b in bid]; imb=[p-math.floor(p) for p in mp]
print("points",n,"hours",round(n/3600,2),"price range",min(mp),max(mp))
print("share of seconds with integer price (ambiguous reconstruction):",round(sum(1 for x in imb if x==0)/n,4))
ch=[ (mid[i+1]-mid[i]) for i in range(n-1)]
print("1s mid change: zero share %.3f ; |Δ|=1 tick %.3f ; >1 tick %.3f"%(sum(1 for c in ch if c==0)/len(ch),sum(1 for c in ch if abs(c)==1)/len(ch),sum(1 for c in ch if abs(c)>1)/len(ch)))
r1=[(mid[i+1]-mid[i])/mid[i]*1e4 for i in range(n-1)]
sd1=st.pstdev(r1); print("1s return stdev %.3f bps -> annualised vol %.1f%%"%(sd1, sd1/1e4*math.sqrt(365*86400)*100))
print("\nA. Zero-skill (random side) expected result by holding horizon, using empirical distribution of mid changes")
print(f"{'hold s':>7} {'E|r| bps':>9} {'p50|r|':>7} {'p90|r|':>7} {'E[win payoff]':>13} {'kept %':>7} {'EV/trade bps':>12} {'EV % of E|r|':>12} {'breakeven accuracy':>18}")
for h in (1,2,5,10,30,60,120,300,600,1800):
    rs=[(mid[i+h]-mid[i])/mid[i]*1e4 for i in range(0,n-h)]
    ab=sorted(abs(x) for x in rs); E=sum(ab)/len(ab)
    G=sum(net_frac(a/1e4,0)*1e4 for a in ab)/len(ab)
    ev=0.5*G-0.5*E
    pstar=E/(E+G) if (E+G)>0 else float('nan')
    print(f"{h:7d} {E:9.3f} {ab[len(ab)//2]:7.3f} {ab[9*len(ab)//10]:7.3f} {G:13.4f} {G/E*100 if E else 0:7.1f} {ev:12.4f} {ev/E*100 if E else 0:12.1f} {pstar:18.4f}")
def evalsig(sig, L, h, lo, hi):
    """sig[i] in {-1,0,1} decided at second i using info up to i; enter mid[i+L], exit mid[i+L+h]. non-overlapping not enforced."""
    raws=[]; nets=[]
    for i in range(lo, min(hi, n-L-h)):
        s=sig[i]
        if s==0: continue
        r=s*(mid[i+L+h]-mid[i+L])/mid[i+L]
        raws.append(r*1e4); nets.append(net_frac(r,0)*1e4)
    if not raws: return None
    k=len(raws); w=sum(1 for x in nets if x>0)/k; z=sum(1 for x in raws if x==0)/k
    m=sum(raws)/k; se=st.pstdev(raws)/math.sqrt(max(1,k/max(1,h)))  # crude: effective n = k/h for overlap
    return dict(n=k,raw=m,t=m/se if se>0 else 0,net=sum(nets)/k,win=w,flat=z)
half=n//2
print("\nB. Top-of-book imbalance signal (from microprice fraction), latency L, hold h. train = first half, test = second half")
print(f"{'thr':>5} {'L':>2} {'h':>4} | {'train n':>8} {'raw bps':>8} {'t~':>6} {'net bps':>8} | {'test n':>7} {'raw bps':>8} {'t~':>6} {'net bps':>8} {'win%':>6} {'flat%':>6}")
for thr in (0.7,0.85,0.95):
    sig=[(1 if x>thr else (-1 if (x<1-thr and x>0) else 0)) for x in imb]
    for L in (1,2,3):
        for h in (2,5,10,30,60):
            a=evalsig(sig,L,h,0,half); b=evalsig(sig,L,h,half,n)
            if a and b: print(f"{thr:5.2f} {L:2d} {h:4d} | {a['n']:8d} {a['raw']:8.4f} {a['t']:6.2f} {a['net']:8.4f} | {b['n']:7d} {b['raw']:8.4f} {b['t']:6.2f} {b['net']:8.4f} {b['win']*100:6.1f} {b['flat']*100:6.1f}")
print("\nC. Momentum / reversal on mid: signal = sign(mid[i]-mid[i-k]) (momentum); reversal is the negative. L=2s")
print(f"{'k':>4} {'h':>4} | {'train raw':>9} {'t~':>6} {'net mom':>8} {'net rev':>8} | {'test raw':>9} {'t~':>6} {'net mom':>8} {'net rev':>8}")
for k in (5,30,120,600):
    sig=[0]*n
    for i in range(k,n):
        d=mid[i]-mid[i-k]; sig[i]=1 if d>0 else (-1 if d<0 else 0)
    rsig=[-x for x in sig]
    for h in (10,60,300):
        a=evalsig(sig,2,h,0,half); b=evalsig(sig,2,h,half,n); ar=evalsig(rsig,2,h,0,half); br=evalsig(rsig,2,h,half,n)
        print(f"{k:4d} {h:4d} | {a['raw']:9.4f} {a['t']:6.2f} {a['net']:8.4f} {ar['net']:8.4f} | {b['raw']:9.4f} {b['t']:6.2f} {b['net']:8.4f} {br['net']:8.4f}")
