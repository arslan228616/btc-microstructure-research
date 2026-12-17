import sys, time, json, collections, statistics as st
sys.path.insert(0, sys.argv[1])
from evm import *
N=int(sys.argv[2])
EXEC="0x233ff29b239abc1d7748605da9b205c3e008626e"; TOPIC="0x8a23ef1120f3e42e722a0c0a599a66d55ab2650ecc39716f57e625684e349cad"
SEL={"2792e706":"close","ec6783f0":"open","8d09f23f":"withdraw","83115825":"stake/unstake","9c96d4a1":"claim/distribute","5f76a1d6":"regSession"}
def words(h): return [h[i:i+64] for i in range(0,len(h),64)]
def decode_batch(inp):
    body=inp[10:]; w=words(body); off=int(w[0],16)//32; n=int(w[off],16); base=off+1; out=[]
    for i in range(n):
        eo=base+int(w[base+i],16)//32; doff=int(w[eo+1],16)//32; iid=w[eo+4]; dl=int(w[eo+doff],16)
        data=body[(eo+doff+1)*64:(eo+doff+1)*64+dl*2]; out.append((data,iid))
    return out
latest=int(rpc("eth_blockNumber",[])["result"],16)
print("latest",latest,time.strftime("%Y-%m-%d %H:%M:%S UTC",time.gmtime()))
ok=collections.Counter(); fail=collections.Counter(); gas_per=[]; lat=[]; ttls=collections.Counter(); per_block=[]; txidx=[]; gprice=[]
for b in range(latest-N+1, latest+1):
    blk=rpc("eth_getBlockByNumber",[hex(b),True]).get("result"); time.sleep(0.65)
    rc=rpc("eth_getBlockReceipts",[hex(b)]).get("result"); time.sleep(0.65)
    if not blk or rc is None: continue
    ts=int(blk["timestamp"],16); gl=int(blk["gasLimit"],16)
    rmap={r["transactionHash"]:r for r in rc}
    nint=0
    for tx in blk["transactions"]:
        if not tx["input"].startswith("0x251fb27d") or (tx["to"] or "").lower()!=EXEC: continue
        r=rmap.get(tx["hash"]); 
        if not r: continue
        calls=decode_batch(tx["input"]); res={}
        for lg in r["logs"]:
            if lg["address"].lower()==EXEC and lg["topics"][0].lower()==TOPIC and len(lg["topics"])>3:
                res[lg["topics"][3][2:].lower()]=int(lg["data"][2:66] or "0",16)==1
        gu=int(r["gasUsed"],16); gas_per.append(gu/max(1,len(calls))); txidx.append((int(tx["transactionIndex"],16),len(blk["transactions"])))
        gprice.append(int(r.get("effectiveGasPrice","0x0"),16)/1e9)
        for data,iid in calls:
            k=SEL.get(data[:8],data[:8]); s=res.get(iid.lower())
            (ok if s else fail)[k]+=1; nint+=1
            w=words(data[8:])
            if k in("open","close"):
                dl=int(w[7 if k=="open" else 3],16); rem=dl-ts
                # infer TTL class and latency for common TTLs
                for T in (30,60,120,300,600,3600):
                    if 0<=T-rem<=20: ttls[T]+=1; lat.append((T,T-rem)); break
                else: ttls["other"]+=1
    per_block.append((gl,nint,int(blk["gasUsed"],16)))
small=[p for p in per_block if p[0]<=3_000_000]
print("blocks",len(per_block),"small",len(small),"; intents per small block: mean %.2f max %d ; small-block gas used mean %.0f (limit 3,000,000) ; share of blocks >80%% full: %.2f"%(st.mean(p[1] for p in small),max(p[1] for p in small),st.mean(p[2] for p in small),sum(1 for p in small if p[2]>2.4e6)/len(small)))
print("intent results OK:",dict(ok)); print("intent results FAILED on-chain:",dict(fail))
tot_ok=sum(ok.values()); tot_f=sum(fail.values()); print("on-chain failure share: %.3f (n=%d)"%(tot_f/max(1,tot_ok+tot_f),tot_ok+tot_f))
print("gas per intent in batch tx: median %.0f p90 %.0f"%(st.median(gas_per),sorted(gas_per)[9*len(gas_per)//10]))
print("batch tx position in block (index/len):",collections.Counter("first" if i==0 else "middle/last" for i,_ in txidx),"; gas price gwei median",st.median(gprice))
print("TTL classes (opens+closes):",dict(ttls))
for T in (300,3600):
    v=sorted(l for t,l in lat if t==T)
    if v: print(f"  inferred sign->inclusion latency for TTL={T}s intents (s, 1s granularity, client clock dependent): n {len(v)} min {v[0]} median {v[len(v)//2]} p90 {v[9*len(v)//10]} max {v[-1]}")
