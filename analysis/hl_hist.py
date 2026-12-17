import sys, json, time, math, urllib.request, statistics as st
sys.path.insert(0, sys.argv[1])
from payoff import *
def info(body):
    req=urllib.request.Request("https://api.hyperliquid.xyz/info",data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    return json.loads(urllib.request.urlopen(req,timeout=20).read())
now=int(time.time()*1000)
c=info({"type":"candleSnapshot","req":{"coin":"BTC","interval":"1m","startTime":now-5000*60000,"endTime":now}})
cl=[float(x["c"]) for x in c]; print("checked",time.strftime("%Y-%m-%d %H:%M UTC",time.gmtime()),"| HL BTC 1m candles:",len(cl),"from",time.strftime("%m-%d %H:%M",time.gmtime(c[0]["t"]/1000)),"to",time.strftime("%m-%d %H:%M",time.gmtime(c[-1]["t"]/1000)))
r1=[math.log(cl[i+1]/cl[i]) for i in range(len(cl)-1)]
print("1m return stdev %.2f bps -> annualised vol %.1f%%"%(st.pstdev(r1)*1e4, st.pstdev(r1)*math.sqrt(525600)*100))
print(f"{'hold':>7} {'E|r| bps':>9} {'p50':>7} {'p90':>7} {'E[g(|r|)]':>10} {'kept %':>7} {'zero-skill EV bps':>17} {'EV % of E|r|':>12} {'breakeven accuracy':>18}")
for h,name in ((1,"1m"),(2,"2m"),(5,"5m"),(15,"15m"),(30,"30m"),(60,"1h"),(240,"4h"),(1440,"24h")):
    rs=[abs(cl[i+h]/cl[i]-1)*1e4 for i in range(0,len(cl)-h)]
    rs.sort(); E=st.mean(rs); G=st.mean(net_frac(a/1e4,0)*1e4 for a in rs)
    print(f"{name:>7} {E:9.2f} {rs[len(rs)//2]:7.2f} {rs[9*len(rs)//10]:7.2f} {G:10.3f} {G/E*100:7.1f} {0.5*(G-E):17.3f} {0.5*(G-E)/E*100:12.1f} {E/(E+G):18.4f}")
m=info({"type":"metaAndAssetCtxs"}); uni=m[0]["universe"]; i=[k for k,u in enumerate(uni) if u["name"]=="BTC"][0]; ctx=m[1][i]
print("BTC ctx: funding(hourly)",ctx.get("funding"),"=> annualised %.2f%% ; mark %s oracle %s mid %s ; OI %s BTC ; maxLeverage %s ; szDecimals %s"%(float(ctx["funding"])*24*365*100,ctx.get("markPx"),ctx.get("oraclePx"),ctx.get("midPx"),ctx.get("openInterest"),uni[i].get("maxLeverage"),uni[i].get("szDecimals")))
fh=info({"type":"fundingHistory","coin":"BTC","startTime":now-30*86400000})
fr=[float(x["fundingRate"]) for x in fh]
if fr: print("BTC hourly funding, last %d h: mean %.6f%%/h (annualised %.2f%%), min %.6f%%, max %.6f%%, share positive %.2f"%(len(fr),st.mean(fr)*100,st.mean(fr)*24*365*100,min(fr)*100,max(fr)*100,sum(1 for x in fr if x>0)/len(fr)))
