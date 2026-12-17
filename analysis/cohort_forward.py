"""Forward test inside the top-by-volume download: pick the cohort using only trades before a
cutoff, then look at the same accounts after it.

Cohort: accounts with at least MIN trades closed before the cutoff and a median holding time
under 60 s on those trades. Nothing about their PnL is used to pick them.

Caveat: the accounts are in the file because of their lifetime volume up to the download, and
an account that kept trading after the cutoff gained volume. The forward numbers are therefore
still somewhat flattering; the follow-up of the first cross-section does not have this problem.

usage: cohort_forward.py data/xsection_top500.jsonl
"""
import calendar, json, math, statistics as st, sys, time

MIN = 30


def raw_pnl(t):
    return t[8] if t[10] else t[6] * t[7] * (1 if t[3] else -1) * (t[5] - t[4]) / t[4]


def stats(trades):
    vol = sum(t[6] * t[7] for t in trades)
    return vol, sum(t[8] - t[9] for t in trades), sum(raw_pnl(t) for t in trades)


def main():
    accounts = [json.loads(line) for line in open(sys.argv[1]) if line.strip()]
    for label, cutoff in (("2026-10-11 00:00", calendar.timegm((2026, 10, 11, 0, 0, 0))),
                          ("2026-10-11 12:00", calendar.timegm((2026, 10, 11, 12, 0, 0))),
                          ("2026-10-11 18:00", calendar.timegm((2026, 10, 11, 18, 0, 0)))):
        print(f"=== cutoff {label} UTC ===")
        for inst, name in ((0, "BTC"), (1, "ETH")):
            rows = []
            for a in accounts:
                before_all = [t for t in a["trades"] if t[1] < cutoff]
                if len(before_all) < MIN or (not a["complete"] and min(t[1] for t in a["trades"]) > cutoff - 3600):
                    continue
                if st.median(t[1] - t[0] for t in before_all) >= 60:
                    continue
                before = [t for t in before_all if t[2] == inst]
                after = [t for t in a["trades"] if t[0] >= cutoff and t[2] == inst]
                if len(before) < 10:
                    continue
                rows.append((stats(before), stats(after) if len(after) >= 10 else None, len(after)))
            if not rows:
                continue
            bv, bn, br = (sum(r[0][i] for r in rows) for i in range(3))
            act = [r for r in rows if r[1]]
            av, an, ar = (sum(r[1][i] for r in act) for i in range(3)) if act else (0, 0, 0)
            print(f" {name}: cohort {len(rows)} accounts | before: volume ${bv / 1e9:.2f}B raw {br / bv * 1e4:+.3f} net {bn / bv * 1e4:+.3f} bps, net>0 {sum(1 for r in rows if r[0][1] > 0)}")
            if act:
                per = sorted(r[1][1] / r[1][0] * 1e4 for r in act)
                print(f"      after : {len(act)} kept trading ({len(rows) - len(act)} stopped) | volume ${av / 1e9:.2f}B raw {ar / av * 1e4:+.3f} net {an / av * 1e4:+.3f} bps (${an:,.0f}), "
                      f"net>0 {sum(1 for x in per if x > 0)}, median account {per[len(per) // 2]:+.3f} bps, p25 {per[len(per) // 4]:+.3f}, p75 {per[3 * len(per) // 4]:+.3f}")
                x = [r[0][1] / r[0][0] * 1e4 for r in act]
                y = [r[1][1] / r[1][0] * 1e4 for r in act]
                if len(x) > 5 and st.pstdev(x) and st.pstdev(y):
                    mx, my = st.mean(x), st.mean(y)
                    corr = sum((p - mx) * (q - my) for p, q in zip(x, y)) / (len(x) * st.pstdev(x) * st.pstdev(y))
                    win = [r for r in act if r[0][1] > 0]
                    lose = [r for r in act if r[0][1] <= 0]
                    f = lambda g: sum(r[1][1] for r in g) / sum(r[1][0] for r in g) * 1e4 if g else float("nan")
                    print(f"      persistence: correlation of before and after net bps across accounts {corr:+.2f}; "
                          f"after-net of accounts positive before {f(win):+.3f} bps (n={len(win)}), negative before {f(lose):+.3f} bps (n={len(lose)})")
        print()


if __name__ == "__main__":
    main()
