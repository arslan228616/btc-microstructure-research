import sys, json, time, urllib.request, urllib.parse, collections, statistics as st
out=sys.argv[1]
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
def get(path):
    req=urllib.request.Request("https://exchange.papertrade.xyz"+path,headers={"User-Agent":UA,"Accept":"application/json","Referer":"https://exchange.papertrade.xyz/"})
    with urllib.request.urlopen(req,timeout=25) as r: return json.loads(r.read())
seen={}; cnt=collections.Counter(); t_start=time.time()
for k in range(14):
    try:
        d=get("/query/protocol/trades/recent")
        for e in d["events"]:
            if e["seq"] in seen: continue
            seen[e["seq"]]=e; cnt[e["wallet"]]+=1
    except Exception as ex: print("recent err",ex)
    time.sleep(5)
ev=sorted(seen.values(), key=lambda e:int(e["seq"]))
span=(ev[-1]["ts"]-ev[0]["ts"])/1000
print("recent-trades events",len(ev),"over",round(span),"s ->",round(len(ev)/max(1,span),2),"events/s ; opens",sum(1 for e in ev if e["kind"]=="open"),"closes",sum(1 for e in ev if e["kind"]=="close"),"other",collections.Counter(e["kind"] for e in ev))
print("unique wallets",len(cnt),"; top by events:",cnt.most_common(8))
rows=[]
for w,c in cnt.most_common(110):
    try:
        lb=get(f"/state/leaderboard/accounts/{w}?window=all").get("selfRow")
        tr=get(f"/query/accounts/{w}/trades?limit=75").get("items",[])
    except Exception as ex:
        print("err",w,ex); time.sleep(1); continue
    if not lb: continue
    holds=[(x["timestampMs"]-x["openedAtMs"])/1000 for x in tr]
    rows.append(dict(w=w,ev=c,pnl=float(lb["totalWindowedPnl"])/1e18,vol=float(lb["totalVolume"])/1e18,paper=float(lb["paperTotal"])/1e18,hold=st.median(holds) if holds else None,n75=len(tr),
                     flat=sum(1 for x in tr if int(x["adjustedPnlRaw"])==0)/max(1,len(tr)),win=sum(1 for x in tr if int(x["adjustedPnlRaw"])>0)/max(1,len(tr)),
                     notional=st.median(float(x["marginRaw"])/1e18*x["leverage"] for x in tr) if tr else None))
    time.sleep(0.2)
json.dump(rows,open(out,"w"))
print("wallets profiled",len(rows),"checked",time.strftime("%Y-%m-%d %H:%M:%S UTC",time.gmtime()))
def bucket(h):
    if h is None: return "n/a"
    return "<15s" if h<15 else "15-60s" if h<60 else "1-5min" if h<300 else "5-30min" if h<1800 else ">30min"
B=collections.OrderedDict((k,[]) for k in ["<15s","15-60s","1-5min","5-30min",">30min","n/a"])
for r in rows: B[bucket(r["hold"])].append(r)
print(f"{'median hold':>11} {'wallets':>7} {'PnL>0':>6} {'sum PnL $':>12} {'sum vol $M':>11} {'PnL/vol bps':>11} {'median PnL/vol':>14} {'med flat%':>9} {'med win%':>8} {'med notional$':>13}")
for k,v in B.items():
    if not v: continue
    sp=sum(r["pnl"] for r in v); sv=sum(r["vol"] for r in v); med=st.median(r["pnl"]/r["vol"]*1e4 for r in v if r["vol"]>0)
    print(f"{k:>11} {len(v):7d} {sum(1 for r in v if r['pnl']>0):6d} {sp:12.0f} {sv/1e6:11.1f} {sp/sv*1e4 if sv else 0:11.3f} {med:14.3f} {st.median(r['flat'] for r in v)*100:9.1f} {st.median(r['win'] for r in v)*100:8.1f} {st.median(r['notional'] for r in v if r['notional']):13.0f}")
tot=[r for r in rows]; print("ALL: wallets",len(tot),"PnL>0:",sum(1 for r in tot if r["pnl"]>0),"sum PnL",round(sum(r["pnl"] for r in tot)),"sum vol $M",round(sum(r["vol"] for r in tot)/1e6,1))
