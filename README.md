# BTC Microstructure & HFT Research Toolkit

A read-only Python research toolkit for studying high-frequency market microstructure, execution latency, and payoff mechanics on BTC / HyperEVM.

> **Read-only by design:** no private keys, no wallets, no transaction signing or order submission. All scripts strictly observe public feeds and analyze historical snapshots.

## Repository Structure

| Path | Description |
|---|---|
| `recorder/recorder.py` | Multi-stream live recorder (Python 3 stdlib only) capturing BBO/trades, EVM block clocks, batch relayer intervals, and 125 ms micro-prices into hourly `.gz` logs. |
| `lib/payoff.py` | Exact payoff & fee model calibrated against observed real fills. |
| `lib/evm.py`, `lib/recdata.py` | Helpers for EVM RPC reads and recorded stream parsing. |
| `analysis/` | Backtesting, cross-sectional cohort analysis, alignment, and fill-verification scripts. |
| `Papertrade_HFT_BTC_report_2026-10-11.md` | Full empirical research report (in Russian) covering findings, execution mechanics, and strategy verdicts. |
| `README_RU.md` | Original Russian documentation. |

## Running the Live Recorder

Requires only Python 3 (standard library):

```bash
python3 recorder/recorder.py >> recorder/recorder.log 2>&1
```

On macOS, prevent sleep during continuous recording:

```bash
caffeinate -i python3 recorder/recorder.py >> recorder/recorder.log 2>&1
```

Stop cleanly with `Ctrl+C` or by creating an empty file `recorder/STOP`.

## Recorded Data Streams

- `hl_bbo`, `hl_trades` — Best bid/offer and trade tape (BTC/ETH)
- `evm_bbo` — HyperEVM block timestamps and precompile BBO reads
- `evm_batch` — Relayer batch counts and expiry margins
- `pt_state`, `pt_proto`, `pt_trades`, `pt_px125` — Protocol limits, LP/payout queue state, fill tape, and 125 ms micro-price snapshots
