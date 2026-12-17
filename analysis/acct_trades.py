import sys, json, time, urllib.request, urllib.parse
out_dir=sys.argv[1]; maxpages=int(sys.argv[2]); addrs=sys.argv[3:]
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
def get(url):
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/json","Referer":"https://exchange.papertrade.xyz/"})
    with urllib.request.urlopen(req,timeout=25) as r: return json.loads(r.read())
for a in addrs:
    items=[]; cur=None
    for p in range(maxpages):
        q={"limit":"75"}
        if cur: q["cursor"]=cur
        qs=urllib.parse.urlencode(sorted(q.items()))
        try:
            d=get(f"https://exchange.papertrade.xyz/query/accounts/{a}/trades?{qs}")
        except Exception as e:
            print(a,"page",p,"error",e); break
        items+=d.get("items",[]); cur=d.get("nextCursor")
        if not cur: break
        time.sleep(0.35)
    json.dump(items,open(f"{out_dir}/trades_{a}.json","w"))
    print(a,"items",len(items),"more" if cur else "complete")
