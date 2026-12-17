"""Summarise the top-by-volume cross-section produced by xsection_top.py.

Accounts are grouped by their median holding time. For each group and instrument it reports
how many accounts are net positive and the volume-weighted result in bps of notional, plus an
hour-by-hour series for the short-hold group to see whether the edge is fading.

usage: xsection_top_report.py data/xsection_top500_*.jsonl
"""
import collections, gzip, json, math, statistics as st, sys, time

SYM = {0: "BTC", 1: "ETH"}
BUCKETS = ["<15s", "15-60s", "1-5min", "5-30min", ">30min"]


def bucket(hold):
    return "<15s" if hold < 15 else "15-60s" if hold < 60 else "1-5min" if hold < 300 else "5-30min" if hold < 1800 else ">30min"


def raw_pnl(t):
    o, c, inst, is_long, entry, exit_, margin, lev, adj, fee, liq = t
    if liq:
        return adj
    return margin * lev * (1 if is_long else -1) * (exit_ - entry) / entry


def main():
    opener = gzip.open if sys.argv[1].endswith(".gz") else open
    with opener(sys.argv[1], "rt") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    d = {"accounts": rows, "fetchedAt": max(a["fetchedAt"] for a in rows)}
    accounts = [a for a in d["accounts"] if len(a["trades"]) >= 20]
    print("fetched", time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(d["fetchedAt"])), "| accounts with >=20 trades:", len(accounts),
          "of", len(d["accounts"]), "| lifetime volume covered $%.1fB" % (sum(a["volume"] for a in d["accounts"]) / 1e9),
          "| lifetime PnL of these accounts $%.1fM" % (sum(a["pnl"] for a in d["accounts"]) / 1e6))
    print("history complete for", sum(1 for a in accounts if a["complete"]), "accounts; the rest show only their latest trades\n")
    for a in accounts:
        a["hold"] = st.median(t[1] - t[0] for t in a["trades"])
        a["bucket"] = bucket(a["hold"])

    for inst in (0, 1):
        print(f"=== {SYM[inst]}: results on the downloaded trades, by median holding time of the account ===")
        print(f"{'hold':>8} {'accts':>5} {'net>0':>5} {'trades':>7} {'volume $B':>9} {'raw bps':>8} {'net bps':>8} {'median acct net bps':>19} {'liq %':>6} {'flat %':>6}")
        for b in BUCKETS:
            rows = []
            for a in accounts:
                if a["bucket"] != b:
                    continue
                tr = [t for t in a["trades"] if t[2] == inst]
                if len(tr) < 10:
                    continue
                vol = sum(t[6] * t[7] for t in tr)
                net = sum(t[8] - t[9] for t in tr)
                rows.append((vol, net, sum(raw_pnl(t) for t in tr), len(tr), sum(t[10] for t in tr), sum(1 for t in tr if t[8] == 0)))
            if not rows:
                continue
            vol = sum(r[0] for r in rows)
            n = sum(r[3] for r in rows)
            print(f"{b:>8} {len(rows):5d} {sum(1 for r in rows if r[1] > 0):5d} {n:7d} {vol / 1e9:9.2f} {sum(r[2] for r in rows) / vol * 1e4:8.3f} "
                  f"{sum(r[1] for r in rows) / vol * 1e4:8.3f} {st.median(r[1] / r[0] * 1e4 for r in rows):19.3f} "
                  f"{sum(r[4] for r in rows) / n * 100:6.1f} {sum(r[5] for r in rows) / n * 100:6.1f}")
        print()

    print("=== Accounts with median hold < 60 s: was every account profitable? (BTC trades only) ===")
    short = []
    for a in accounts:
        if a["hold"] >= 60:
            continue
        tr = [t for t in a["trades"] if t[2] == 0]
        if len(tr) < 30:
            continue
        vol = sum(t[6] * t[7] for t in tr)
        short.append((sum(t[8] - t[9] for t in tr) / vol * 1e4, vol, len(tr), a))
    short.sort(key=lambda r: r[0])
    if short:
        v = [r[0] for r in short]
        print(f"accounts {len(short)}; net>0: {sum(1 for x in v if x > 0)}; net bps quantiles min/p25/median/p75/max: "
              f"{v[0]:.3f} / {v[len(v) // 4]:.3f} / {v[len(v) // 2]:.3f} / {v[3 * len(v) // 4]:.3f} / {v[-1]:.3f}")
        still = sum(1 for r in short if d["fetchedAt"] - r[3]["lastActive"] < 3600)
        print(f"still active in the last hour: {still}; stopped earlier: {len(short) - still}")
        for label, cond in (("still active", lambda r: d["fetchedAt"] - r[3]["lastActive"] < 3600),
                            ("stopped", lambda r: d["fetchedAt"] - r[3]["lastActive"] >= 3600)):
            grp = [r for r in short if cond(r)]
            if grp:
                vol = sum(r[1] for r in grp)
                print(f"   {label:13s}: accounts {len(grp):3d}, net>0 {sum(1 for r in grp if r[0] > 0):3d}, volume-weighted net {sum(r[0] * r[1] for r in grp) / vol:.3f} bps, volume ${vol / 1e9:.2f}B")
    print()

    print("=== Short-hold accounts (median hold < 60 s), BTC, by hour of close (UTC) ===")
    hours = collections.OrderedDict()
    for a in accounts:
        if a["hold"] >= 60:
            continue
        for t in a["trades"]:
            if t[2] != 0:
                continue
            h = hours.setdefault(t[1] // 3600 * 3600, [0, 0.0, 0.0, 0.0, set()])
            h[0] += 1
            h[1] += t[6] * t[7]
            h[2] += t[8] - t[9]
            h[3] += raw_pnl(t)
            h[4].add(a["address"])
    print(f"{'hour':>11} {'accts':>5} {'trades':>6} {'volume $M':>10} {'raw bps':>8} {'net bps':>8} {'net $':>10}")
    for k in sorted(hours):
        n, vol, net, raw, who = hours[k]
        if vol:
            print(f"{time.strftime('%m-%d %H:00', time.gmtime(k)):>11} {len(who):5d} {n:6d} {vol / 1e6:10.1f} {raw / vol * 1e4:8.3f} {net / vol * 1e4:8.3f} {net:10.0f}")


if __name__ == "__main__":
    main()
