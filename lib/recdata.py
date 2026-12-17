"""Loads the recorder output (data/rec/YYYY-MM-DD/<stream>_HH.jsonl[.gz])."""
import glob, gzip, json, os

REC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "rec")


def rows(stream, days=None):
    """Yields decoded rows of one stream in file order (chronological)."""
    paths = sorted(glob.glob(os.path.join(REC, "*", f"{stream}_*.jsonl")) + glob.glob(os.path.join(REC, "*", f"{stream}_*.jsonl.gz")),
                   key=lambda p: (os.path.basename(os.path.dirname(p)), os.path.basename(p).split(".")[0]))
    for path in paths:
        if days and os.path.basename(os.path.dirname(path)) not in days:
            continue
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except ValueError:
                    continue   # a partially written last line


def load_hl_bbo(coin="BTC", days=None):
    """Columns sorted by local receive time: recv_ms, hl_time_ms, bid, bid_sz, ask, ask_sz."""
    cols = ([], [], [], [], [], [])
    for r in rows("hl_bbo", days):
        if r[2] != coin:
            continue
        for col, v in zip(cols, (r[0], r[1], float(r[3]), float(r[4]), float(r[5]), float(r[6]))):
            col.append(v)
    return cols


def load_blocks(inst=0, days=None, price_scale=None):
    """Per EVM block: (first_seen_ms, block, block_ts, bid_raw, ask_raw), raw = price * price_scale."""
    scale = price_scale or (10 if inst == 0 else 100)
    out, seen = [], set()
    for r in rows("evm_bbo", days):
        if r[2] in seen:
            continue
        seen.add(r[2])
        bid, ask = (r[4], r[5]) if inst == 0 else (r[6], r[7])
        out.append((r[1], r[2], r[3], round(bid * scale), round(ask * scale)))
    out.sort(key=lambda b: b[1])
    return out


def load_state(inst=0, days=None):
    """(recv_ms, paused, long_oi, short_oi, long_cap, short_cap, net_oi_cap_usd) in asset units."""
    out = []
    for r in rows("pt_state", days):
        oi = r[3].get(str(inst))
        if oi:
            out.append((r[0], r[2], oi[0], oi[1], oi[2], oi[3], r[4][1] if r[4] else None))
    return out


def load_queue(days=None):
    """(recv_ms, lp_usd, queue_total_usd)."""
    return [(r[0], r[1]["lp"], r[2]["total"]) for r in rows("pt_proto", days)]
