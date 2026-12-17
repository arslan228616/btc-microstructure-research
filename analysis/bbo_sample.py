"""Read-only sampler: EVM-block BBO precompile (via Multicall3.aggregate => blockNumber + result) vs live HL l2Book."""
import sys, time, json, urllib.request, threading
sys.path.insert(0, sys.argv[1])
from evm import *
out=sys.argv[2]; DUR=float(sys.argv[3])
BBO="000000000000000000000000000000000000080e"
MC="0xcA11bde05977b3631167028862bE2a173976CA11"
# aggregate((address,bytes)[]) selector 0x252dba42
def enc_agg(targets_datas):
    n=len(targets_datas)
    head="%064x"%32 + "%064x"%n
    offs=[]; tails=[]; cur=32*n
    for t,d in targets_datas:
        db=bytes.fromhex(d)
        tail="%064x"%int(t,16) + "%064x"%64 + "%064x"%len(db) + d.ljust(((len(d)+63)//64)*64,"0")
        offs.append(cur); tails.append(tail); cur+=len(tail)//2
    return "0x252dba42"+head+"".join("%064x"%o for o in offs)+"".join(tails)
# calls: BBO(asset 0), getCurrentBlockTimestamp() on multicall itself (0x0f28c97d)
data=enc_agg([(BBO,"0"*64),(MC[2:],"0f28c97d")])
rows=[]; lock=threading.Lock(); stop=time.time()+DUR
def evm_loop():
    while time.time()<stop:
        t0=time.time()
        try:
            res,err=call(MC,data)
            t1=time.time()
            if res:
                h=res[2:]; w=[h[i:i+64] for i in range(0,len(h),64)]
                bn=int(w[0],16)
                # returnData array at offset w[1]
                ao=int(w[1],16)//32; n=int(w[ao],16); base=ao+1
                e0=base+int(w[base],16)//32; e1=base+int(w[base+1],16)//32
                bid=int(w[e0+1],16); ask=int(w[e0+2],16); bts=int(w[e1+1],16)
                with lock: rows.append({"k":"evm","t0":t0,"t1":t1,"block":bn,"bts":bts,"bid":bid/10,"ask":ask/10})
        except Exception as e:
            with lock: rows.append({"k":"evm_err","t0":t0,"e":str(e)[:100]})
        time.sleep(max(0,0.72-(time.time()-t0)))
def hl_loop():
    while time.time()<stop:
        t0=time.time()
        try:
            req=urllib.request.Request("https://api.hyperliquid.xyz/info",data=json.dumps({"type":"l2Book","coin":"BTC"}).encode(),headers={"Content-Type":"application/json"})
            d=json.loads(urllib.request.urlopen(req,timeout=10).read()); t1=time.time()
            with lock: rows.append({"k":"hl","t0":t0,"t1":t1,"time":d["time"],"bid":float(d["levels"][0][0]["px"]),"ask":float(d["levels"][1][0]["px"])})
        except Exception as e:
            with lock: rows.append({"k":"hl_err","t0":t0,"e":str(e)[:100]})
        time.sleep(max(0,0.33-(time.time()-t0)))
a=threading.Thread(target=evm_loop); b=threading.Thread(target=hl_loop); a.start(); b.start(); a.join(); b.join()
json.dump(rows,open(out,"w"))
print("rows",len(rows),{k:sum(1 for r in rows if r["k"]==k) for k in ("evm","hl","evm_err","hl_err")})
