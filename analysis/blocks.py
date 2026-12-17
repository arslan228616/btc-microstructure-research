import sys, time, json, collections
sys.path.insert(0, sys.argv[1])
from evm import *
N=int(sys.argv[2]) if len(sys.argv)>2 else 25
EX="0x6cd5661646289fb6e65ea5c032310fded797d0a2"
SEL={"0x2792e706":"close","0xec6783f0":"open","0x8d09f23f":"withdraw","0x83115825":"stake/unstake","0x9c96d4a1":"claim/distribute","0x5f76a1d6":"regSession"}
def words(h): return [h[i:i+64] for i in range(0,len(h),64)]
def decode_batch(inp):
    # execute((address,bytes,uint256,uint256,bytes32)[])
    body=inp[10:]
    w=words(body)
    off=int(w[0],16)//32
    n=int(w[off],16)
    base=off+1
    out=[]
    for i in range(n):
        eo=base+int(w[base+i],16)//32
        target="0x"+w[eo][24:]
        doff=int(w[eo+1],16)//32
        flagA=int(w[eo+2],16); flagB=int(w[eo+3],16); iid=w[eo+4]
        dl=int(w[eo+doff],16)
        data=body[(eo+doff+1)*64:(eo+doff+1)*64+dl*2]
        out.append((target,data,flagA,flagB,iid))
    return out
latest=int(rpc("eth_blockNumber",[])["result"],16)
print("latest",latest, time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()))
senders=collections.Counter(); tos=collections.Counter(); ttl=[]; kinds=collections.Counter(); perblock=[]
levs=[]
for b in range(latest-N+1, latest+1):
    r=rpc("eth_getBlockByNumber",[hex(b),True]).get("result")
    if not r: print(b,"no block"); continue
    ts=int(r["timestamp"],16); gu=int(r["gasUsed"],16); gl=int(r["gasLimit"],16)
    nb=0; no=0; nc=0; other=0
    for tx in r["transactions"]:
        inp=tx["input"]
        if inp.startswith("0x251fb27d"):
            nb+=1; senders[tx["from"]]+=1; tos[tx["to"]]+=1
            try:
                for (target,data,fa,fb,iid) in decode_batch(inp):
                    k=SEL.get("0x"+data[:8],"0x"+data[:8]); kinds[k]+=1
                    w=words(data[8:])
                    if k=="open":
                        no+=1; dl=int(w[7],16); ttl.append(("open",dl-ts)); levs.append(int(w[4],16))
                    elif k=="close":
                        nc+=1; dl=int(w[3],16); ttl.append(("close",dl-ts))
            except Exception as e:
                print("decode err",e)
        else:
            other+=1
    perblock.append((b,ts,len(r["transactions"]),nb,no,nc,gu,gl))
    print(f"blk {b} ts {ts} txs {len(r['transactions']):3d} batchTx {nb} opens {no:3d} closes {nc:3d} other {other:3d} gasUsed {gu:>9d} / {gl}")
print("batch tx 'to' (BatchExecutor):",dict(tos))
print("relayer senders:",dict(senders))
print("intent kinds:",dict(kinds))
import statistics as st
for k in ("open","close"):
    v=sorted(x for kk,x in ttl if kk==k)
    if v: print(k,"deadline - blockTs (s): n",len(v),"min",v[0],"p10",v[len(v)//10],"median",v[len(v)//2],"p90",v[9*len(v)//10],"max",v[-1])
dts=[perblock[i+1][1]-perblock[i][1] for i in range(len(perblock)-1)]
print("block dt (s):",collections.Counter(dts))
print("gasLimits:",collections.Counter(p[7] for p in perblock))
if levs: print("leverage dist:",collections.Counter(levs).most_common(8))
