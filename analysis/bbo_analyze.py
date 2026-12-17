import json,sys,statistics as st,collections,bisect
rows=json.load(open(sys.argv[1]))
evm=[r for r in rows if r["k"]=="evm"]; hl=[r for r in rows if r["k"]=="hl"]
print("evm samples",len(evm),"hl samples",len(hl),"errors",sum(1 for r in rows if r["k"].endswith("err")))
print("evm rtt ms median",round(st.median((r["t1"]-r["t0"])*1000 for r in evm)),"hl rtt ms median",round(st.median((r["t1"]-r["t0"])*1000 for r in hl)))
# spread stats
print("HL spread ticks:",collections.Counter(round(r["ask"]-r["bid"],1) for r in hl).most_common(5))
print("EVM spread ticks:",collections.Counter(round(r["ask"]-r["bid"],1) for r in evm).most_common(5))
# first sighting of each block
first={}
for r in evm:
    if r["block"] not in first: first[r["block"]]=r
blocks=sorted(first)
print("distinct blocks seen",len(blocks),"span",blocks[0],blocks[-1], "bts span",first[blocks[0]]["bts"],first[blocks[-1]]["bts"])
# HL server-time series
hl_t=[r["time"] for r in hl]; hl_mid=[(r["bid"]+r["ask"])/2 for r in hl]
# 1) per-block: precompile mid vs HL mid at HL server time closest to block ts*1000 + offset
def hl_at(tms):
    i=bisect.bisect_right(hl_t,tms)-1
    return hl_mid[i] if i>=0 else None
best=None
for off in range(-1500,2501,100):
    errs=[]
    for b in blocks:
        r=first[b]; m=hl_at(r["bts"]*1000+off)
        if m is None: continue
        errs.append(abs((r["bid"]+r["ask"])/2-m)/m*1e4)
    if errs:
        v=(st.mean(errs),off,len(errs),sum(1 for e in errs if e<1e-9)/len(errs))
        if best is None or v<best: best=v
        if off%500==0: print(f"  offset {off:+5d} ms: mean |precompile mid - HL mid(t)| = {v[0]:.3f} bps, exact-match share {v[3]:.2f}, n {v[2]}")
print("best alignment offset (ms rel. to block ts*1000):",best[1],"mean abs diff bps",round(best[0],3),"exact match share",round(best[3],2))
# 2) staleness as seen by client: at the moment block first seen (t1), compare with latest HL mid received before that moment
errs=[]
hl_recv=[r["t1"] for r in hl]
for b in blocks:
    r=first[b]; i=bisect.bisect_right(hl_recv,r["t1"])-1
    if i<0: continue
    errs.append(abs((r["bid"]+r["ask"])/2-hl_mid[i])/hl_mid[i]*1e4)
errs.sort()
print("client-side |block price - concurrent HL mid| bps: median",round(errs[len(errs)//2],3),"p90",round(errs[9*len(errs)//10],3),"max",round(errs[-1],3))
# 3) per-block mid changes
mids=[(first[b]["bid"]+first[b]["ask"])/2 for b in blocks]
ch=[abs(mids[i+1]-mids[i])/mids[i]*1e4 for i in range(len(mids)-1) if blocks[i+1]-blocks[i]==1]
if ch:
    ch.sort(); print("consecutive-block |Δmid| bps: n",len(ch),"zero share",round(sum(1 for c in ch if c==0)/len(ch),2),"median",round(ch[len(ch)//2],3),"p90",round(ch[9*len(ch)//10],3),"max",round(ch[-1],3))
