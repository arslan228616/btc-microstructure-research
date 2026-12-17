#!/usr/bin/env python3
"""Read-only recorder for the Papertrade / Hyperliquid data that cannot be fetched later.

It never signs, never sends transactions and needs no wallet. Standard library only.

Streams (one JSON array per line, hourly files under data/rec/YYYY-MM-DD/):
  hl_bbo    [recv_ms, hl_time_ms, coin, bid_px, bid_sz, ask_px, ask_sz]      Hyperliquid websocket
  hl_trades [recv_ms, hl_time_ms, coin, side, px, sz, tid]                   Hyperliquid websocket
  evm_bbo   [t0_ms, t1_ms, block, block_ts, btc_bid, btc_ask, eth_bid, eth_ask]  block clock + precompile read.
            Caution: an eth_call read of the precompile returns the LIVE book at call time, not the
            price transactions of that block executed at. Use pt_trades (or the Hyperliquid BBO at
            block_ts + 0.1 s) for execution prices.
  evm_batch [seen_ms, block, block_ts, n_tx, gas_used, [[kind, deadline_minus_ts], ...]]  relayer batches
  pt_state  [recv_ms, indexed_block, paused, {inst: [longOi, shortOi, longCap, shortCap]}, intake]
  pt_proto  [recv_ms, {summary balances/paper}, {queue}]
  pt_trades [recv_ms, seq, ts_ms, wallet, inst, side, lev, notional, pos_id, kind, entry, exit, pnl, gap]
  pt_px125  [recv_ms, inst, from_ms, interval_ms, base_ms, [offsets], [prices]]   Papertrade microprice tiles

Stop: Ctrl-C, SIGTERM, or create a file named STOP next to this script.
"""
import base64, gzip, json, os, shutil, signal, socket, ssl, struct, sys, threading, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "data", "rec")
COINS = ["BTC", "ETH"]
HL_WS_HOST, HL_WS_PATH = "api.hyperliquid.xyz", "/ws"
RPC = "https://rpc.hyperliquid.xyz/evm"          # public limit: 100 requests/min; we stay near 80
PT = "https://exchange.papertrade.xyz"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
BATCH_EXECUTOR = "0x233ff29b239abc1d7748605da9b205c3e008626e"
MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11"
BBO_PRECOMPILE = "000000000000000000000000000000000000080e"
KIND = {"ec6783f0": "open", "2792e706": "close", "8d09f23f": "withdraw", "83115825": "stake",
        "9c96d4a1": "claim", "5f76a1d6": "session"}

stop = threading.Event()
counts = {}
counts_lock = threading.Lock()


def now_ms():
    return time.time_ns() // 1_000_000


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), msg, flush=True)


class Sink:
    """Appends lines to hourly files and gzips an hour once it is finished."""

    def __init__(self):
        self.lock = threading.Lock()
        self.files = {}   # stream -> (hour_key, handle, path)

    def write(self, stream, row):
        line = json.dumps(row, separators=(",", ":")) + "\n"
        key = time.strftime("%Y-%m-%d/%H", time.gmtime())
        with self.lock:
            cur = self.files.get(stream)
            if cur is None or cur[0] != key:
                if cur:
                    cur[1].close()
                    threading.Thread(target=self._gzip, args=(cur[2],), daemon=True).start()
                day, hour = key.split("/")
                os.makedirs(os.path.join(OUT, day), exist_ok=True)
                path = os.path.join(OUT, day, f"{stream}_{hour}.jsonl")
                cur = (key, open(path, "a", buffering=1), path)
                self.files[stream] = cur
            cur[1].write(line)
        with counts_lock:
            counts[stream] = counts.get(stream, 0) + 1

    @staticmethod
    def _gzip(path):
        try:
            with open(path, "rb") as src, gzip.open(path + ".gz", "wb") as dst:
                shutil.copyfileobj(src, dst)
            os.remove(path)
        except OSError as e:
            log(f"gzip failed for {path}: {e}")

    def close(self):
        with self.lock:
            for _, handle, _ in self.files.values():
                handle.close()


sink = Sink()


# ---------- minimal websocket client (RFC 6455, text frames, no extensions) ----------
class WebSocket:
    def __init__(self, host, path, timeout=45):
        raw = socket.create_connection((host, 443), timeout=15)
        self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
        self.sock.settimeout(timeout)
        self.buf = b""
        self.send_lock = threading.Lock()
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                           f"Sec-WebSocket-Version: 13\r\nUser-Agent: research-recorder\r\n\r\n").encode())
        while b"\r\n\r\n" not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("closed during handshake")
            self.buf += chunk
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("handshake refused: " + head[:120].decode("latin1"))

    def _exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("socket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send(self, opcode, payload):
        mask = os.urandom(4)
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        with self.send_lock:
            self.sock.sendall(head + mask + body)

    def send_text(self, text):
        self._send(0x1, text.encode())

    def recv_text(self):
        parts = []
        while True:
            b0, b1 = self._exact(2)
            opcode, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exact(8))[0]
            mask = self._exact(4) if b1 & 0x80 else None
            data = self._exact(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 0x9:
                self._send(0xA, data)
            elif opcode == 0x8:
                raise ConnectionError("server closed the websocket")
            elif opcode in (0x0, 0x1, 0x2):
                parts.append(data)
                if b0 & 0x80:
                    return b"".join(parts).decode("utf-8", "replace")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def hl_ws_loop():
    backoff = 1
    while not stop.is_set():
        ws = None
        try:
            ws = WebSocket(HL_WS_HOST, HL_WS_PATH)
            for coin in COINS:
                for kind in ("bbo", "trades"):
                    ws.send_text(json.dumps({"method": "subscribe", "subscription": {"type": kind, "coin": coin}}))
            log("hl websocket connected")
            backoff = 1
            last_ping = time.time()
            while not stop.is_set():
                if time.time() - last_ping > 25:
                    ws.send_text('{"method":"ping"}')
                    last_ping = time.time()
                msg = json.loads(ws.recv_text())
                t = now_ms()
                channel, data = msg.get("channel"), msg.get("data")
                if channel == "bbo":
                    bid, ask = data["bbo"]
                    if bid and ask:
                        sink.write("hl_bbo", [t, data["time"], data["coin"], bid["px"], bid["sz"], ask["px"], ask["sz"]])
                elif channel == "trades":
                    for tr in data:
                        sink.write("hl_trades", [t, tr["time"], tr["coin"], tr["side"], tr["px"], tr["sz"], tr.get("tid")])
        except Exception as e:  # reconnect on any failure; the gap is visible in recv timestamps
            if not stop.is_set():
                log(f"hl websocket error: {type(e).__name__}: {e}; reconnecting in {backoff}s")
                stop.wait(backoff)
                backoff = min(backoff * 2, 30)
        finally:
            if ws:
                ws.close()


# ---------- HyperEVM ----------
def rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(RPC, data=body, headers={"Content-Type": "application/json", "User-Agent": "research-recorder"})
    with urllib.request.urlopen(req, timeout=10) as r:
        out = json.loads(r.read())
    if "error" in out:
        raise RuntimeError(str(out["error"])[:160])
    return out["result"]


def _aggregate_calldata(calls):
    """Multicall3.aggregate((address,bytes)[]) -> (blockNumber, bytes[])."""
    n = len(calls)
    offsets, tails, cur = [], [], 32 * n
    for target, data in calls:
        padded = data.ljust(((len(data) + 63) // 64) * 64, "0")
        tail = f"{int(target, 16):064x}{64:064x}{len(data) // 2:064x}{padded}"
        offsets.append(cur)
        tails.append(tail)
        cur += len(tail) // 2
    return "0x252dba42" + f"{32:064x}{n:064x}" + "".join(f"{o:064x}" for o in offsets) + "".join(tails)


BBO_CALL = _aggregate_calldata([(BBO_PRECOMPILE, f"{0:064x}"), (BBO_PRECOMPILE, f"{1:064x}"),
                                (MULTICALL3[2:], "0f28c97d")])  # 0f28c97d = getCurrentBlockTimestamp()


def evm_bbo_loop():
    last_block = 0
    while not stop.is_set():
        t0 = now_ms()
        try:
            res = rpc("eth_call", [{"to": MULTICALL3, "data": BBO_CALL}, "latest"])
            t1 = now_ms()
            w = [res[2:][i:i + 64] for i in range(0, len(res) - 2, 64)]
            block = int(w[0], 16)
            arr = int(w[1], 16) // 32
            base = arr + 1
            e = [base + int(w[base + i], 16) // 32 for i in range(3)]
            if block != last_block:
                last_block = block
                sink.write("evm_bbo", [t0, t1, block, int(w[e[2] + 1], 16),
                                       int(w[e[0] + 1], 16) / 10, int(w[e[0] + 2], 16) / 10,
                                       int(w[e[1] + 1], 16) / 100, int(w[e[1] + 2], 16) / 100])
        except Exception as ex:
            log(f"evm_bbo error: {type(ex).__name__}: {str(ex)[:120]}")
            stop.wait(3)
        stop.wait(max(0.0, 0.9 - (now_ms() - t0) / 1000))


def _decode_batch(inp):
    body = inp[10:]
    w = [body[i:i + 64] for i in range(0, len(body), 64)]
    off = int(w[0], 16) // 32
    n = int(w[off], 16)
    base = off + 1
    out = []
    for i in range(n):
        eo = base + int(w[base + i], 16) // 32
        doff = int(w[eo + 1], 16) // 32
        dlen = int(w[eo + doff], 16)
        data = body[(eo + doff + 1) * 64:(eo + doff + 1) * 64 + dlen * 2]
        kind = KIND.get(data[:8], data[:8])
        args = [data[8:][j:j + 64] for j in range(0, len(data) - 8, 64)]
        deadline = int(args[7], 16) if kind == "open" else int(args[3], 16) if kind == "close" else None
        out.append((kind, deadline))
    return out


def evm_batch_loop():
    """Samples one block every few seconds to track relayer latency (deadline minus block time) and load."""
    last = 0
    while not stop.is_set():
        try:
            blk = rpc("eth_getBlockByNumber", ["latest", True])
            number, ts = int(blk["number"], 16), int(blk["timestamp"], 16)
            if number != last:
                last = number
                intents = []
                for tx in blk["transactions"]:
                    if (tx.get("to") or "").lower() == BATCH_EXECUTOR and tx["input"].startswith("0x251fb27d"):
                        try:
                            intents += [[k, (d - ts) if d is not None else None] for k, d in _decode_batch(tx["input"])]
                        except (ValueError, IndexError):
                            intents.append(["undecoded", None])
                sink.write("evm_batch", [now_ms(), number, ts, len(blk["transactions"]), int(blk["gasUsed"], 16), intents])
        except Exception as ex:
            log(f"evm_batch error: {type(ex).__name__}: {str(ex)[:120]}")
        stop.wait(5)


# ---------- Papertrade public read-only endpoints ----------
def pt_get(path):
    req = urllib.request.Request(PT + path, headers={"User-Agent": UA, "Accept": "application/json",
                                                     "Referer": PT + "/"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def guarded(name, period, fn):
    """Runs fn every `period` seconds; backs off on HTTP 429 and keeps going on other errors."""
    def run():
        while not stop.is_set():
            t0 = time.time()
            wait = period
            try:
                fn()
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    retry = e.headers.get("Retry-After")
                    wait = max(period, float(retry) if retry and retry.isdigit() else 30)
                log(f"{name} http {e.code}; next try in {wait:.0f}s")
            except Exception as e:
                log(f"{name} error: {type(e).__name__}: {str(e)[:120]}")
            stop.wait(max(0.05, wait - (time.time() - t0)))
    return run


_state_prev = [None]


def poll_state():
    d = pt_get("/state/trading")
    inst = {str(i[0]): [int(x) / 1e18 for x in i[-4:]] for i in d["instruments"]}
    intake = d.get("intake")
    row = [d["indexedThroughBlock"], d["tradingPaused"], inst,
           [intake[0], int(intake[2]) / 1e18, intake[3]] if intake else None]
    if row[1:] != _state_prev[0]:
        _state_prev[0] = row[1:]
        sink.write("pt_state", [now_ms()] + row)


def poll_proto():
    s = pt_get("/query/protocol/summary")
    q = pt_get("/query/protocol/queue-summary")
    f = lambda v: int(v) / 1e18
    sink.write("pt_proto", [now_ms(),
                            {"block": s["source"]["block"], "tvl": f(s["balances"]["tvl"]), "margin": f(s["balances"]["margin"]),
                             "lp": f(s["balances"]["lp"]), "volume": f(s["activity"]["volume"]), "open": s["activity"]["open"],
                             "paperSupply": f(s["paper"]["supply"]), "tailProgress": f(s["paper"]["tailProgress"]),
                             "feesLifetime": f(s["fees"]["lifetime"])},
                            {"total": f(q["total"]), "count": q["count"]}])


_last_seq = [0]


def poll_trades():
    events = sorted(pt_get("/query/protocol/trades/recent")["events"], key=lambda e: int(e["seq"]))
    if not events:
        return
    t = now_ms()
    gap = bool(_last_seq[0]) and int(events[0]["seq"]) > _last_seq[0]   # the 50-event window rolled past us
    for e in events:
        seq = int(e["seq"])
        if seq <= _last_seq[0]:
            continue
        sink.write("pt_trades", [t, seq, e["ts"], e["wallet"], e["instrumentId"], e["side"], e["leverage"],
                                 e["notionalUsd"], e["positionId"], e["kind"], e["entry"], e["exit"], e["pnlUsd"], gap])
        gap = False
    _last_seq[0] = int(events[-1]["seq"])


_tiles_done = set()


def poll_px125():
    """Papertrade keeps 125 ms microprice tiles for 5 minutes only; fetch each finished minute once."""
    minute = (now_ms() // 60000) * 60000
    for inst in (0, 1):
        for start in (minute - 180000, minute - 120000, minute - 60000):
            if (inst, start) in _tiles_done:
                continue
            d = pt_get(f"/query/markets/{inst}/price-history?fromMs={start}&intervalMs=125&toMs={start + 60000}")
            if d["coverage"]["complete"]:
                _tiles_done.add((inst, start))
                sink.write("pt_px125", [now_ms(), inst, start, 125, d["baseTimeMs"], d["timeOffsetsMs"], d["columns"]["price"]])
    for key in [k for k in _tiles_done if k[1] < minute - 600000]:
        _tiles_done.discard(key)


def status_loop():
    prev = {}
    while not stop.wait(60):
        with counts_lock:
            cur = dict(counts)
        log("rows/min: " + ", ".join(f"{k} {cur[k] - prev.get(k, 0)}" for k in sorted(cur)))
        prev = cur
        if os.path.exists(os.path.join(HERE, "STOP")):
            log("STOP file found")
            stop.set()


def already_running(pid_path):
    """True if another recorder holds the pid file; two writers would duplicate every row."""
    try:
        pid = int(open(pid_path).read())
        os.kill(pid, 0)
        return pid != os.getpid()
    except (OSError, ValueError):
        return False


def main():
    pid_path = os.path.join(HERE, "recorder.pid")
    if already_running(pid_path):
        log("another recorder is already running (see recorder.pid); not starting a second one")
        return
    with open(pid_path, "w") as f:
        f.write(str(os.getpid()))
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    log(f"recorder started, writing to {OUT}")
    workers = [hl_ws_loop, evm_bbo_loop, evm_batch_loop, status_loop,
               guarded("pt_state", 2, poll_state), guarded("pt_proto", 20, poll_proto),
               guarded("pt_trades", 3, poll_trades), guarded("pt_px125", 30, poll_px125)]
    threads = [threading.Thread(target=w, daemon=True) for w in workers]
    for t in threads:
        t.start()
    while not stop.is_set():
        stop.wait(1)
    log("stopping")
    time.sleep(1.5)
    sink.close()
    try:
        os.remove(pid_path)
    except OSError:
        pass


if __name__ == "__main__":
    main()
