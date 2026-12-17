import sys, json, glob
sys.path.insert(0, sys.argv[1])
from payoff import *
errs=[]; n=0; by_inst={0:[],1:[]}; zero_cases=[]
for fn in sorted(glob.glob(sys.argv[2]+"/trades_*.json")):
    for x in json.load(open(fn)):
        if x["kind"]!="PositionClosed": continue
        adj=float(x["adjustedPnlRaw"])/1e18
        eR=int(x["entryPriceRaw"]); xR=int(x["exitPriceRaw"]); d=1 if x["isLong"] else -1
        N=float(x["marginRaw"])/1e18*x["leverage"]; p=PARAMS[x["instrumentId"]]
        fav=d*(xR-eR)
        if fav<=0: continue
        db=eR//50000
        m_raw=fav-db
        pred=0.0
        if m_raw>0:
            mv=m_raw/eR
            pred=N*mv*scale(mv,p)
        if adj>0:
            errs.append(abs(pred-adj)/adj); by_inst[x["instrumentId"]].append(abs(pred-adj)/adj)
        else:
            zero_cases.append((x["instrumentId"],fav,db,pred,adj))
        n+=1
errs.sort()
print("favourable-move closes:",n,"; with adj>0:",len(errs))
print("Variant E (integer deadband floor(entryRaw/50000) in raw price ticks; adjusted = pre-fee): median rel err %.2e p90 %.2e p99 %.2e max %.2e"%(errs[len(errs)//2],errs[9*len(errs)//10],errs[99*len(errs)//100],errs[-1]))
for i,v in by_inst.items():
    v.sort(); print("  inst",i,"n",len(v),"median %.2e max %.2e"%(v[len(v)//2],v[-1]))
print("favourable moves that paid exactly 0 (inside deadband): n =",len(zero_cases))
import collections
print("  (inst, favourable raw ticks, deadband ticks) top:",collections.Counter((i,f,db) for i,f,db,_,_ in zero_cases).most_common(8))
print("  any zero-paid case where formula predicted >0:",sum(1 for *_,pred,adj in zero_cases if pred>1e-9))
