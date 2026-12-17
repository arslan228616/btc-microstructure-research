"""Download recent trades of the highest-volume accounts, whether or not they are still active.

Selecting by lifetime volume (not by current activity or PnL) removes most of the
survivorship bias of the first cross-section. Read-only public endpoints.

Resumable: every finished account is appended to OUT (one JSON object per line), and a rerun
skips the accounts already there. The account list is frozen in OUT + ".accounts.json".

usage: xsection_top.py OUT.jsonl [leaderboard_pages=20] [max_trade_pages=8] [workers=3]
"""
import concurrent.futures, http.client, json, os, sys, threading, time, urllib.error, urllib.parse, urllib.request

PT = "https://exchange.papertrade.xyz"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def get(path, tries=8):
    for attempt in range(tries):
        req = urllib.request.Request(PT + path, headers={"User-Agent": UA, "Accept": "application/json", "Referer": PT + "/"})
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise
            retry = e.headers.get("Retry-After")
            time.sleep(float(retry) if retry and retry.isdigit() else 10 * (attempt + 1))
        except (OSError, http.client.HTTPException, ValueError):
            # resets and timeouts, e.g. after the computer slept
            time.sleep(3 * (attempt + 1))
    raise RuntimeError("gave up on " + path)


def fetch_account(a, max_pages):
    trades, cursor, complete = [], None, False
    for _ in range(max_pages):
        q = [("limit", 75)] if cursor is None else [("cursor", cursor), ("limit", 75)]
        d = get(f"/query/accounts/{a['address']}/trades?" + urllib.parse.urlencode(q))
        for x in d["items"]:
            trades.append([x["openedAtMs"] // 1000, x["timestampMs"] // 1000, x["instrumentId"], 1 if x["isLong"] else 0,
                           int(x["entryPriceRaw"]), int(x["exitPriceRaw"]), int(x["marginRaw"]) / 1e18, x["leverage"],
                           int(x["adjustedPnlRaw"]) / 1e18, int(x["userPaidFeeRaw"]) / 1e18, 1 if x["kind"] == "Liquidated" else 0])
        cursor = d.get("nextCursor")
        if not cursor:
            complete = True
            break
        time.sleep(0.15)
    return dict(a, trades=trades, complete=complete, fetchedAt=int(time.time()))


def main():
    out = sys.argv[1]
    lb_pages = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    max_pages = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else 3
    listing = out + ".accounts.json"
    if os.path.exists(listing):
        accounts = json.load(open(listing))
    else:
        accounts = []
        for page in range(lb_pages):
            q = urllib.parse.urlencode([("page", page), ("pageSize", 25), ("sortDir", "desc"), ("sortKey", "totalVolume"), ("window", "all")])
            for a in get("/state/leaderboard/accounts?" + q)["accounts"]:
                accounts.append({"address": a["address"], "pnl": int(a["totalWindowedPnl"]) / 1e18, "volume": int(a["totalVolume"]) / 1e18,
                                 "lastActive": a["lastActiveTs"], "paper": int(a["paperTotal"]) / 1e18})
            time.sleep(0.2)
        json.dump(accounts, open(listing, "w"))
    done = set()
    if os.path.exists(out):
        for line in open(out):
            try:
                done.add(json.loads(line)["address"])
            except ValueError:
                pass
    todo = [a for a in accounts if a["address"] not in done]
    print(f"accounts {len(accounts)}, volume covered ${sum(a['volume'] for a in accounts) / 1e9:.1f}B, already done {len(done)}, to do {len(todo)}", flush=True)
    lock = threading.Lock()
    with open(out, "a", buffering=1) as f, concurrent.futures.ThreadPoolExecutor(workers) as pool:
        for i, res in enumerate(pool.map(lambda a: fetch_account(a, max_pages), todo)):
            with lock:
                f.write(json.dumps(res, separators=(",", ":")) + "\n")
            if i % 50 == 0:
                print(i, res["address"][:10], len(res["trades"]), flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
