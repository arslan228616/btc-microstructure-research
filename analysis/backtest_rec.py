"""Backtest of hypothesis A on the recorder output: enter with the Hyperliquid top-of-book
imbalance, leave when it turns, trade against the Papertrade LP at the block mid.

What is modelled
  information   only Hyperliquid BBO updates already *received* by this machine at decision time
  fills         the mid of the EVM block the intent lands in. A block stamped T executes at the
                Hyperliquid BBO of about T + 0.1 s (94.6% exact match on real trade prints), so the
                block price is rebuilt from the recorded Hyperliquid feed. Positions that would
                span a hole in the recording are dropped, not closed at an invented price.
  latency       signing -> block, drawn from the relayer latency observed in the same recording
                (opens and closes separately); --extra-lat adds pessimistic seconds
  rejections    no open while trading is paused, the payout queue is non-empty, the side's OI
                headroom is smaller than the position, or the relayer's net-OI cap would be crossed
  payoff        the exact settlement formula (integer deadband, impact, 2% win fee)
  liquidation   hard bust at 1/leverage - bust buffer; the whole margin is lost

What is NOT modelled: relayer rate limits, selective delays, feed outages on the trading side.

usage: backtest_rec.py [--days D1,D2] [--notional 2000000] [--lev 200] [--train 0.5]
                       [--extra-lat 0] [--lat-open N --lat-close N] [--step-ms 250] [--inst 0]
"""
import argparse, bisect, collections, itertools, math, os, random, statistics as st, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
import recdata
from payoff import exact_net, bust_move

MOM_WINDOWS = (4, 8, 16)   # seconds
EXEC_OFFSET_MS = 100       # block stamped T executes at the Hyperliquid BBO of about T + 0.1 s


class Data:
    def __init__(self, days, inst, step_ms):
        coin = "BTC" if inst == 0 else "ETH"
        self.inst, self.scale = inst, 10 if inst == 0 else 100
        recv, hlt, bid, bsz, ask, asz = recdata.load_hl_bbo(coin, days)
        if len(recv) < 1000:
            raise SystemExit("not enough recorded data yet")
        # Execution price of the EVM block stamped T = Hyperliquid mid as of T + EXEC_OFFSET_MS in
        # Hyperliquid time (calibrated against real trade prints, see calibrate_rec.py). The
        # precompile read through eth_call is NOT used: it returns the live book, not the block's price.
        order = sorted(range(len(hlt)), key=lambda i: hlt[i])
        ht = [hlt[i] for i in order]
        self.sec0 = ht[0] // 1000 + 1
        self.block_ts, self.block_mid = [], []
        j = 0
        for sec in range(self.sec0, ht[-1] // 1000):
            target = sec * 1000 + EXEC_OFFSET_MS
            while j + 1 < len(ht) and ht[j + 1] <= target:
                j += 1
            i = order[j]
            self.block_ts.append(sec)
            # None across a recording gap: the last known quote is too old to stand for the block price
            self.block_mid.append((round(bid[i] * self.scale) + round(ask[i] * self.scale)) // 2 if target - ht[j] <= 5000 else None)
        self.state = recdata.load_state(inst, days)
        self.state_t = [s[0] for s in self.state]
        self.queue = recdata.load_queue(days)
        self.queue_t = [x[0] for x in self.queue]
        # decision grid: features from the last BBO update received at or before each tick
        start = recv[0] + max(MOM_WINDOWS) * 1000
        end = recv[-1] - 30_000
        self.ticks, self.imb, self.mid, self.stale = [], [], [], []
        self.mom = {w: [] for w in MOM_WINDOWS}
        i = 0
        for t in range(start, end, step_ms):
            while i + 1 < len(recv) and recv[i + 1] <= t:
                i += 1
            size = bsz[i] + asz[i]
            self.ticks.append(t)
            self.imb.append(bsz[i] / size if size > 0 else 0.5)
            self.mid.append((bid[i] + ask[i]) / 2)
            self.stale.append(t - recv[i] > 3000)
            for w in MOM_WINDOWS:
                j = bisect.bisect_right(recv, t - w * 1000) - 1
                fresh = j >= 0 and (t - w * 1000) - recv[j] <= 3000
                self.mom[w].append((bid[i] + ask[i]) / 2 - (bid[j] + ask[j]) / 2 if fresh else 0.0)
                if not fresh:
                    self.stale[-1] = True   # just after a recording gap: no valid history for momentum yet
        self.lat = {"open": [], "close": []}
        for r in recdata.rows("evm_batch", days):
            for kind, rem in r[5]:
                if kind in self.lat and rem is not None:
                    for ttl in (300, 3600):
                        if 0 <= ttl - rem <= 30:
                            self.lat[kind].append(ttl - rem)

    def block_at(self, sec):
        """Index of the block stamped `sec`; None outside the recording or inside a gap."""
        k = sec - self.sec0
        if k < 0 or k >= len(self.block_mid) or self.block_mid[k] is None:
            return None
        return k

    def admissible(self, t, side, notional):
        k = bisect.bisect_right(self.queue_t, t) - 1
        if k >= 0 and self.queue[k][2] > 0:
            return False
        k = bisect.bisect_right(self.state_t, t) - 1
        if k < 0:
            return True
        _, paused, long_oi, short_oi, long_cap, short_cap, net_cap = self.state[k]
        px = self.mid[0]
        size = notional / px
        if paused or (long_cap - long_oi if side > 0 else short_cap - short_oi) < size:
            return False
        return net_cap is None or abs((long_oi - short_oi + side * size) * px) <= net_cap


def simulate(d, p, lo, hi, args, seed=7):
    """p = (imbalance threshold, momentum window s, min momentum ticks, flip threshold, max hold s, stop ticks)."""
    thr, mw, mom_min, flip, tmax, stop_ticks = p
    rng = random.Random(seed)
    mom = d.mom[mw]
    tick_size = 1.0 if d.inst == 0 else 0.1
    bust = bust_move(args.lev, d.inst)

    def latency(kind):
        fixed = args.lat_open if kind == "open" else args.lat_close
        base = fixed if fixed is not None else (rng.choice(d.lat[kind]) if d.lat[kind] else 3)
        return base + args.extra_lat

    trades, rejected, dropped, side, ready, entry_k, entry_t = [], 0, 0, 0, 0, None, 0
    for n in range(lo, hi):
        t = d.ticks[n]
        if d.stale[n]:
            if side:
                side, dropped = 0, dropped + 1   # the recording has a hole here; do not invent an exit
            continue
        if t < ready:
            continue
        if side == 0:
            s = 1 if (d.imb[n] >= thr and mom[n] >= mom_min * tick_size) else -1 if (d.imb[n] <= 1 - thr and -mom[n] >= mom_min * tick_size) else 0
            if s == 0:
                continue
            if not d.admissible(t, s, args.notional):
                rejected += 1
                ready = t + 1000   # retry once a second, so the count is in signal-seconds
                continue
            k = d.block_at(t // 1000 + latency("open"))
            if k is None:
                continue
            side, entry_k, entry_t = s, k, t
            ready = d.block_ts[k] * 1000 + 500
            continue
        signed = side * (d.imb[n] - 0.5)
        adverse = -side * (d.mid[n] - d.block_mid[entry_k] / d.scale)
        if not (signed <= -flip or t - entry_t >= tmax * 1000 or adverse >= stop_ticks * tick_size):
            continue
        k = d.block_at(t // 1000 + latency("close"))
        if k is None:
            continue
        if k <= entry_k:
            k = d.block_at(d.block_ts[entry_k] + 1)
            if k is None:
                continue
        entry = d.block_mid[entry_k]
        liq_at = next((j for j in range(entry_k + 1, k + 1)
                       if d.block_mid[j] is not None and -side * (d.block_mid[j] - entry) / entry >= bust), None)
        if liq_at is not None:
            k, net, raw = liq_at, -1.0 / args.lev, side * (d.block_mid[liq_at] - entry) / entry
        else:
            net, raw = exact_net(entry, d.block_mid[k], side > 0, d.inst), side * (d.block_mid[k] - entry) / entry
        trades.append((d.block_ts[entry_k], d.block_ts[k], side, net * 1e4, raw * 1e4, liq_at is not None))
        side, ready = 0, d.block_ts[k] * 1000 + 500
    return trades, rejected


def summary(trades):
    if len(trades) < 2:
        return None
    net = [t[3] for t in trades]
    sd = st.pstdev(net)
    return dict(n=len(net), net=st.mean(net), t=st.mean(net) / (sd / math.sqrt(len(net))) if sd else 0.0, raw=st.mean(t[4] for t in trades),
                win=sum(1 for x in net if x > 0) / len(net), flat=sum(1 for x in net if x == 0) / len(net),
                hold=st.median(t[1] - t[0] for t in trades), liq=sum(1 for t in trades if t[5]), total=sum(net))


def line(tag, s, rejected=None):
    if not s:
        return f"   {tag}: fewer than 2 trades"
    rej = "" if rejected is None else f"  rejected signals {rejected}"
    return (f"   {tag}: trades {s['n']:5d}  net {s['net']:+.4f} bps/notional (t={s['t']:+.2f})  raw {s['raw']:+.4f}  win {s['win'] * 100:4.1f}%  "
            f"flat {s['flat'] * 100:4.1f}%  hold {s['hold']:.0f}s  liq {s['liq']}  sum {s['total']:+.1f} bps{rej}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", default=None)
    ap.add_argument("--inst", type=int, default=0)
    ap.add_argument("--notional", type=float, default=2_000_000)
    ap.add_argument("--lev", type=int, default=200)
    ap.add_argument("--train", type=float, default=0.5)
    ap.add_argument("--extra-lat", type=int, default=0)
    ap.add_argument("--lat-open", type=int, default=None)
    ap.add_argument("--lat-close", type=int, default=None)
    ap.add_argument("--step-ms", type=int, default=250)
    args = ap.parse_args()
    d = Data(args.days.split(",") if args.days else None, args.inst, args.step_ms)
    n = len(d.ticks)
    cut = int(n * args.train)
    fmt = lambda ms: time.strftime("%m-%d %H:%M", time.gmtime(ms / 1000))
    print(f"data {fmt(d.ticks[0])} .. {fmt(d.ticks[-1])} UTC ({(d.ticks[-1] - d.ticks[0]) / 3.6e6:.2f} h), ticks {n}, seconds with a block price {sum(1 for m in d.block_mid if m is not None)}; "
          f"train until {fmt(d.ticks[cut])}; notional ${args.notional:,.0f}, leverage {args.lev}x (bust at {bust_move(args.lev, args.inst) * 1e4:.1f} bps)")
    for kind in ("open", "close"):
        v = sorted(d.lat[kind])
        print(f"latency {kind}: " + (f"{args.lat_open if kind == 'open' else args.lat_close}s fixed" if (args.lat_open if kind == "open" else args.lat_close) is not None
                                     else f"empirical n={len(v)}, median {v[len(v) // 2] if v else 'n/a'}s, p90 {v[9 * len(v) // 10] if v else 'n/a'}s") + f", extra {args.extra_lat}s")
    grid = list(itertools.product((0.8, 0.9, 0.95), (4, 8, 16), (0, 1, 2), (0.2, 0.35), (30, 90, 300), (3, 8)))
    scored = []
    for p in grid:
        tr, _ = simulate(d, p, 0, cut, args)
        s = summary(tr)
        if s and s["n"] >= 30:
            scored.append((s["net"], p, s))
    if not scored:
        raise SystemExit("no parameter set produced 30 trades on the training part; record more data")
    scored.sort(reverse=True)
    pos_train = sum(1 for x in scored if x[0] > 0)
    print(f"\ntrain: {len(scored)} parameter sets with >=30 trades, {pos_train} net positive, median net {st.median(x[0] for x in scored):+.4f} bps")
    tests = []
    for _, p, _ in scored:
        tr, _ = simulate(d, p, cut, n, args)
        s = summary(tr)
        if s:
            tests.append(s["net"])
    if tests:
        print(f"test : the same sets, {sum(1 for x in tests if x > 0)} of {len(tests)} net positive, median net {st.median(tests):+.4f} bps")
    print("\nbest five on train, then the same parameters on test (imbalance thr, momentum window s, min ticks, flip, max hold s, stop ticks):")
    for _, p, s in scored[:5]:
        tr, rej = simulate(d, p, cut, n, args)
        print(f" {p}")
        print(line("train", s))
        print(line("test ", summary(tr), rej))
    best = scored[0][1]
    tr, _ = simulate(d, best, cut, n, args)
    if tr:
        print(f"\ntest part by hour for the top training set {best}:")
        hours = collections.OrderedDict()
        for t in tr:
            hours.setdefault(t[1] // 3600 * 3600, []).append(t[3])
        for h, v in hours.items():
            print(f"   {time.strftime('%m-%d %H:00', time.gmtime(h))}  trades {len(v):4d}  net {st.mean(v):+.4f} bps  sum {sum(v):+.2f}")


if __name__ == "__main__":
    main()
