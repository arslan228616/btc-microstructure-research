import sys, json, time, urllib.request
out=sys.argv[1]; inst=sys.argv[2]; interval=int(sys.argv[3]); tile=int(sys.argv[4]); ntiles=int(sys.argv[5])
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
now=int(time.time()*1000); t1=(now//tile)*tile
series={}
for k in range(ntiles):
    a=t1-(k+1)*tile; b=t1-k*tile
    url=f"https://exchange.papertrade.xyz/query/markets/{inst}/price-history?fromMs={a}&intervalMs={interval}&toMs={b}"
    try:
        req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/json","Referer":"https://exchange.papertrade.xyz/"})
        d=json.loads(urllib.request.urlopen(req,timeout=25).read())
    except Exception as e:
        print("tile",k,"error",e); break
    n=len(d["timeOffsetsMs"])
    for off,p in zip(d["timeOffsetsMs"],d["columns"]["price"]): series[d["baseTimeMs"]+off]=p
    print("tile",k,time.strftime("%H:%M:%S",time.gmtime(a/1000)),"n",n,"complete",d["coverage"]["complete"],"gaps",len(d["gapIndices"]))
    if n==0: break
    time.sleep(0.4)
ks=sorted(series)
json.dump([[k,series[k]] for k in ks],open(out,"w"))
print("points",len(ks),"from",time.strftime("%m-%d %H:%M:%S",time.gmtime(ks[0]/1000)),"to",time.strftime("%m-%d %H:%M:%S",time.gmtime(ks[-1]/1000)))
