"""Report for followup.py: did the wallets that looked profitable keep it up after they were picked?

usage: followup_report.py data/followup_*.json
"""
import collections, json, math, statistics as st, sys, time

SYM = {0: "BTC", 1: "ETH"}
BUCKETS = ["<15s", "15-60s", "1-5min", "5-30min", ">30min"]


def bucket(hold):
    if hold is None:
        return None
    return "<15s" if hold < 15 else "15-60s" if hold < 60 else "1-5min" if hold < 300 else "5-30min" if hold < 1800 else ">30min"


def raw_pnl(t):
    return t[8] if t[10] else t[6] * t[7] * (1 if t[3] else -1) * (t[5] - t[4]) / t[4]


def main():
    d = json.load(open(sys.argv[1]))
    fmt = lambda s: time.strftime("%m-%d %H:%M", time.gmtime(s))
    print(f"wallets {len(d['wallets'])}; trades opened between {fmt(d['cutoff'])} and {fmt(d['fetchedAt'])} UTC ({(d['fetchedAt'] - d['cutoff']) / 3600:.1f} h)\n")
    for inst in (0, 1, None):
        name = SYM.get(inst, "BTC+ETH")
        print(f"=== {name}: results AFTER selection, by the holding-time group the wallet was in when picked ===")
        print(f"{'group':>8} {'picked':>6} {'traded':>6} {'net>0':>5} {'trades':>7} {'volume $B':>9} {'raw bps':>8} {'net bps':>8} {'median wallet':>13} {'net $':>10}")
        for b in BUCKETS:
            group = [w for w in d["wallets"] if bucket(w["hold"]) == b]
            rows = []
            for w in group:
                tr = [t for t in w["trades"] if inst is None or t[2] == inst]
                if len(tr) < 10:
                    continue
                vol = sum(t[6] * t[7] for t in tr)
                rows.append((vol, sum(t[8] - t[9] for t in tr), sum(raw_pnl(t) for t in tr), len(tr)))
            if not rows:
                print(f"{b:>8} {len(group):6d} {0:6d}")
                continue
            vol = sum(r[0] for r in rows)
            print(f"{b:>8} {len(group):6d} {len(rows):6d} {sum(1 for r in rows if r[1] > 0):5d} {sum(r[3] for r in rows):7d} {vol / 1e9:9.2f} "
                  f"{sum(r[2] for r in rows) / vol * 1e4:8.3f} {sum(r[1] for r in rows) / vol * 1e4:8.3f} {st.median(r[1] / r[0] * 1e4 for r in rows):13.3f} {sum(r[1] for r in rows):10.0f}")
        print()

    print("=== Wallets picked with median hold < 60 s: before vs after (all instruments) ===")
    print(f"{'wallet':12s} {'before bps':>10} {'after trades':>12} {'after vol $M':>12} {'after raw':>9} {'after net':>9} {'t':>6} {'after net $':>11} {'last trade':>11}")
    short = [w for w in d["wallets"] if w["hold"] is not None and w["hold"] < 60]
    for w in sorted(short, key=lambda w: -sum(t[6] * t[7] for t in w["trades"])):
        tr = w["trades"]
        before = w["pnl_before"] / w["vol_before"] * 1e4 if w["vol_before"] else float("nan")
        if not tr:
            print(f"{w['address'][:10]:12s} {before:10.3f} {'stopped':>12}")
            continue
        vol = sum(t[6] * t[7] for t in tr)
        per = [(t[8] - t[9]) / (t[6] * t[7]) * 1e4 for t in tr]
        sd = st.pstdev(per) if len(per) > 1 else 0
        tstat = st.mean(per) / (sd / math.sqrt(len(per))) if sd else float("nan")
        print(f"{w['address'][:10]:12s} {before:10.3f} {len(tr):12d} {vol / 1e6:12.1f} {sum(raw_pnl(t) for t in tr) / vol * 1e4:9.3f} "
              f"{sum(t[8] - t[9] for t in tr) / vol * 1e4:9.3f} {tstat:6.2f} {sum(t[8] - t[9] for t in tr):11.0f} {fmt(max(t[1] for t in tr)):>11}")

    print("\n=== Same wallets, BTC only, by hour of close (UTC) ===")
    hours = collections.OrderedDict()
    for w in short:
        for t in w["trades"]:
            if t[2] != 0:
                continue
            h = hours.setdefault(t[1] // 3600 * 3600, [0, 0.0, 0.0, 0.0, set()])
            h[0] += 1
            h[1] += t[6] * t[7]
            h[2] += t[8] - t[9]
            h[3] += raw_pnl(t)
            h[4].add(w["address"])
    print(f"{'hour':>11} {'wallets':>7} {'trades':>6} {'volume $M':>10} {'raw bps':>8} {'net bps':>8} {'net $':>9}")
    for k in sorted(hours):
        n, vol, net, raw, who = hours[k]
        print(f"{fmt(k):>11} {len(who):7d} {n:6d} {vol / 1e6:10.1f} {raw / vol * 1e4:8.3f} {net / vol * 1e4:8.3f} {net:9.0f}")


if __name__ == "__main__":
    main()
