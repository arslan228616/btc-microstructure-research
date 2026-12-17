"""Papertrade payoff.

`exact_net` reproduces settled trades to ~1e-13 relative error (checked on 2,546
favourable closes, 2026-10-11). Parameters are the live values from /state/trading
on that date; re-read them before relying on this file.
"""
PARAMS = {
    0: dict(base=0.10, rate_mult=15000.0, ref_notional=100000.0, pos_mult=814.598, price_scale=10),   # BTC
    1: dict(base=0.10, rate_mult=15000.0, ref_notional=100000.0, pos_mult=483.979, price_scale=100),  # ETH
}
DEADBAND_DIV = 50000
WIN_FEE = 0.02
BUST_BUFFER = {0: 0.000476041580087574, 1: 0.000481304050180130}


def scale(move, p):
    """Impact scale for a favourable move (fraction of entry price, after deadband)."""
    if move <= 0:
        return 0.0
    t1 = 1.0 / (move * p["rate_mult"])
    t2 = p["ref_notional"] / (1e6 * move * p["pos_mult"])
    return (1.0 - p["base"]) / (1.0 + t1 + t2)


def exact_net(entry_raw, exit_raw, is_long, inst=0, win_fee=WIN_FEE):
    """Net PnL per $1 of notional, from integer raw prices (price * price_scale).

    Loss: the raw move, nothing added. Win: integer deadband, impact scale, then the win fee.
    Liquidation is not handled here; see `bust_move`.
    """
    d = 1 if is_long else -1
    fav = d * (exit_raw - entry_raw)
    if fav <= 0:
        return fav / entry_raw
    m = fav - entry_raw // DEADBAND_DIV
    if m <= 0:
        return 0.0
    mv = m / entry_raw
    return mv * scale(mv, PARAMS[inst]) * (1.0 - win_fee)


def bust_move(leverage, inst=0):
    """Adverse move (fraction of entry) at which the hard liquidation fires; the whole margin is lost."""
    return 1.0 / leverage - BUST_BUFFER[inst]


def net_frac(move_frac, inst=0, win_fee=WIN_FEE):
    """Continuous approximation (deadband = 1/50000 of price). Kept for the early analysis scripts."""
    if move_frac <= 0:
        return move_frac
    m = move_frac - 1.0 / DEADBAND_DIV
    if m <= 0:
        return 0.0
    return m * scale(m, PARAMS[inst]) * (1.0 - win_fee)


if __name__ == "__main__":
    entry = 831000  # BTC $83,100.0
    for bps in (0.5, 1, 2, 5, 10, 20, 100):
        ticks = round(entry * bps / 1e4)
        g = exact_net(entry, entry + ticks, True) * 1e4
        print(f"{bps:6.1f} bps -> win {g:8.4f} bps, loss {-ticks / entry * 1e4:9.4f} bps")
