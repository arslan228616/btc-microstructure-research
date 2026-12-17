"""Out-of-sample follow-up of the wallets profiled in the first cross-section.

The 110 wallets were picked on 2026-10-11 12:43 UTC because they were active then. Their trades
*after* that moment are free of the selection: a wallet that kept trading and lost is counted,
a wallet that stopped simply has no new trades.

usage: followup.py data/snapshots_2026-10-11/xsection.json OUT.json [cutoff_unix=1791722626]
"""
import concurrent.futures, json, os, sys, time, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xsection_top import get


def fetch_since(address, cutoff):
    out, cursor = [], None
    for _ in range(60):
        q = [("limit", 75)] if cursor is None else [("cursor", cursor), ("limit", 75)]
        d = get(f"/query/accounts/{address}/trades?" + urllib.parse.urlencode(q))
        for x in d["items"]:
            if x["openedAtMs"] // 1000 >= cutoff:
                out.append([x["openedAtMs"] // 1000, x["timestampMs"] // 1000, x["instrumentId"], 1 if x["isLong"] else 0,
                            int(x["entryPriceRaw"]), int(x["exitPriceRaw"]), int(x["marginRaw"]) / 1e18, x["leverage"],
                            int(x["adjustedPnlRaw"]) / 1e18, int(x["userPaidFeeRaw"]) / 1e18, 1 if x["kind"] == "Liquidated" else 0])
        cursor = d.get("nextCursor")
        if not cursor or (d["items"] and d["items"][-1]["timestampMs"] // 1000 < cutoff):
            break
        time.sleep(0.15)
    return out


def main():
    wallets = json.load(open(sys.argv[1]))
    cutoff = int(sys.argv[3]) if len(sys.argv) > 3 else 1791722626
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        new = list(pool.map(lambda w: fetch_since(w["w"], cutoff), wallets))
    json.dump({"cutoff": cutoff, "fetchedAt": int(time.time()),
               "wallets": [dict(address=w["w"], hold=w["hold"], pnl_before=w["pnl"], vol_before=w["vol"], trades=t) for w, t in zip(wallets, new)]},
              open(sys.argv[2], "w"))
    print("saved", sum(len(t) for t in new), "trades after", time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(cutoff)))


if __name__ == "__main__":
    main()
