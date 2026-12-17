"""Calibrations from the recorder output that the backtest depends on.

1. Which Hyperliquid moment does an EVM block's execution price correspond to?
2. How long does an intent take from signing to inclusion (relayer latency)?
3. How fast does the price move per block, and how much OI headroom is there?

usage: calibrate_rec.py [YYYY-MM-DD ...]
"""
import bisect, collections, os, statistics as st, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
import recdata


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))] if v else float("nan")


def main():
    days = sys.argv[1:] or None
    recv, hlt, bid, bsz, ask, asz = recdata.load_hl_bbo("BTC", days)
    blocks = recdata.load_blocks(0, days)
    if not recv or not blocks:
        print("no data yet")
        return
    span_h = (recv[-1] - recv[0]) / 3.6e6
    print(f"data: {time.strftime('%Y-%m-%d %H:%M', time.gmtime(recv[0] / 1000))} .. {time.strftime('%m-%d %H:%M', time.gmtime(recv[-1] / 1000))} UTC "
          f"({span_h:.2f} h) | HL BBO updates (BTC) {len(recv)} | EVM blocks {len(blocks)}")
    lag = [r - t for r, t in zip(recv, hlt)]
    print(f"HL feed lag at this machine (receive time minus HL time): median {q(lag, .5):.0f} ms, p90 {q(lag, .9):.0f} ms, p99 {q(lag, .99):.0f} ms")
    gaps = [b - a for a, b in zip(recv, recv[1:])]
    print(f"HL BBO update spacing: median {q(gaps, .5):.0f} ms, p99 {q(gaps, .99):.0f} ms, gaps over 5 s: {sum(1 for g in gaps if g > 5000)}")
    missing = (blocks[-1][1] - blocks[0][1] + 1) - len(blocks)
    print(f"EVM blocks missed by the 0.9 s poll: {missing} of {blocks[-1][1] - blocks[0][1] + 1}")

    # 1. Execution price <-> HL time, from real executions. The price a block traded at is taken
    #    from Papertrade trade prints; an eth_call read of the precompile is the live book instead.
    order = sorted(range(len(hlt)), key=lambda i: hlt[i])
    ht = [hlt[i] for i in order]
    hm = [(bid[i] + ask[i]) / 2 for i in order]
    prints = {}
    for r in recdata.rows("pt_trades", days):
        if r[4] == 0 and r[9] != "liq":
            price = r[10] if r[9] == "open" else r[11]
            if price is not None:
                prints.setdefault(r[1] // 1_000_000, (r[2], price))
    order_b = sorted(prints)
    informative = [b for i, b in enumerate(order_b) if i and b - order_b[i - 1] <= 3 and prints[b][1] != prints[order_b[i - 1]][1]]
    print(f"\n1. Execution price timing. Blocks with a BTC trade print: {len(order_b)}; price changed since the previous print: {len(informative)} (only these are informative)")
    if len(informative) >= 20:
        best = (-1, None)
        for off in range(-1500, 1501, 100):
            ok = n = 0
            for b in informative:
                ts, price = prints[b]
                i = bisect.bisect_right(ht, ts + off) - 1
                if i < 0 or ts + off - ht[i] > 3000:
                    continue
                n += 1
                ok += hm[i] == price
            if n:
                best = max(best, (ok / n, off))
                if off % 500 == 0 or abs(off) <= 200:
                    print(f"   executed price == HL mid at block time {off:+5d} ms: {ok / n:.3f}")
        print(f"   best offset {best[1]:+d} ms (match {best[0]:.3f}) -> a block stamped T executes at the HL BBO as of about T{best[1] / 1000:+.1f} s")
        live = {b[1]: (b[3] + b[4]) / 20 for b in blocks}
        both = [b for b in informative if b in live]
        if both:
            print(f"   eth_call precompile read == executed price on those blocks: {sum(1 for b in both if live[b] == prints[b][1]) / len(both):.3f} (it is the live book, do not use it as the block price)")
    else:
        print("   not enough price changes yet; rerun after more data")

    # 2. relayer latency from deadlines of intents signed with the default 3600 s (and 300 s) lifetime
    lat, per_block, gas = collections.defaultdict(list), [], []
    for r in recdata.rows("evm_batch", days):
        _, block, ts, ntx, gas_used, intents = r
        per_block.append(len(intents))
        gas.append(gas_used)
        for kind, rem in intents:
            if kind in ("open", "close") and rem is not None:
                for ttl in (300, 3600):
                    if 0 <= ttl - rem <= 30:
                        lat[kind].append(ttl - rem)
    print("\n2. Relayer latency, signing -> block (seconds, 1 s resolution, depends on the signer's clock)")
    for kind in ("open", "close"):
        v = lat[kind]
        if v:
            dist = collections.Counter(v)
            print(f"   {kind:5s} n {len(v):5d}  median {q(v, .5)}  p75 {q(v, .75)}  p90 {q(v, .9)}  p99 {q(v, .99)}  share<=2s {sum(1 for x in v if x <= 2) / len(v):.2f}"
                  f"  distribution {dict(sorted(dist.items())[:8])}")
    if per_block:
        print(f"   sampled blocks {len(per_block)}: intents per block mean {st.mean(per_block):.2f}, p99 {q(per_block, .99)}; block gas used mean {st.mean(gas):,.0f}, share above 2.4M {sum(1 for g in gas if g > 2.4e6) / len(gas):.2f}")

    # 3. per-block moves and OI headroom
    mids = [(b[3] + b[4]) / 2 for b in blocks]
    moves = [abs(mids[k] - mids[k - 1]) / mids[k - 1] * 1e4 for k in range(1, len(blocks)) if blocks[k][1] == blocks[k - 1][1] + 1]
    print(f"\n3. BTC execution mid, block to block: unchanged {sum(1 for m in moves if m == 0) / len(moves):.3f}, mean |move| {st.mean(moves):.4f} bps, p99 {q(moves, .99):.3f} bps, max {max(moves):.2f} bps")
    spreads = collections.Counter((b[4] - b[3]) // 10 for b in blocks)
    print(f"   precompile spread in $1 ticks: {dict(spreads.most_common(4))}")
    state = recdata.load_state(0, days)
    if state:
        px = mids[-1] / 10
        hl_, hs_ = [(s[4] - s[2]) * px / 1e6 for s in state], [(s[5] - s[3]) * px / 1e6 for s in state]
        net = [(s[2] - s[3]) * px / 1e6 for s in state]
        print(f"   OI headroom, $M: long median {q(hl_, .5):.2f} (p10 {q(hl_, .1):.2f}), short median {q(hs_, .5):.2f} (p10 {q(hs_, .1):.2f}); "
              f"net OI $M median {q(net, .5):+.1f}, range {min(net):+.1f}..{max(net):+.1f}; relayer net cap {state[-1][6] / 1e6 if state[-1][6] else float('nan'):.0f}")
        print(f"   share of time headroom < $5M: long {sum(1 for x in hl_ if x < 5) / len(hl_):.2f}, short {sum(1 for x in hs_ if x < 5) / len(hs_):.2f}; paused share {sum(1 for s in state if s[1]) / len(state):.3f}")
    queue = recdata.load_queue(days)
    if queue:
        print(f"   LP $M: min {min(x[1] for x in queue) / 1e6:.2f}, last {queue[-1][1] / 1e6:.2f}; payout queue non-empty in {sum(1 for x in queue if x[2] > 0) / len(queue):.3f} of samples")


if __name__ == "__main__":
    main()
