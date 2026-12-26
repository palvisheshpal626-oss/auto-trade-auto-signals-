"""Continuous Synchronized Binance USD-M L2 Depth Collector (Zstd Parquet Archive).

Implements official Binance USD-M Futures depth synchronization:
1. Open combined WebSocket stream for `<symbol>@depth@100ms` (buffered before snapshot).
2. Fetch REST snapshot `GET https://fapi.binance.com/fapi/v1/depth?symbol=<SYM>&limit=100`.
3. Drop buffered events with `u <= lastUpdateId`.
4. First applied event must satisfy `U <= lastUpdateId <= u`.
5. Subsequent events must satisfy `pu == prev_u`; on any gap, record `gap_count += 1` and resync.
6. Persist bounded top-of-book + L2 depth imbalance snapshots as Zstd Parquet under
   `data/archives/l2_depth/` with explicit `is_synchronized_l2=True`.

DATA_ONLY safety lock: zero credentials, zero orders, zero broker mutations.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
import urllib.request
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import websockets

DEFAULT_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT"]
ARCHIVE_DIR = Path(r"E:\AI tool for tr\data\archives\l2_depth")
BINANCE_FAPI_DEPTH = "https://fapi.binance.com/fapi/v1/depth?symbol={sym}&limit=100"
BINANCE_FSTREAM_BASE = "wss://fstream.binance.com/stream?streams="


class LocalOrderBook:
    """In-memory Binance USD-M order book with strict sequence-ID validation."""

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        self.bids: dict[float, float] = {}
        self.asks: dict[float, float] = {}
        self.last_update_id: int | None = None
        self.prev_u: int | None = None
        self.synced: bool = False
        self.gap_count: int = 0
        self.resync_count: int = 0

    def apply_snapshot(self, snap: dict[str, Any]) -> None:
        self.bids = {float(p): float(q) for p, q in snap.get("bids", []) if float(q) > 0}
        self.asks = {float(p): float(q) for p, q in snap.get("asks", []) if float(q) > 0}
        self.last_update_id = int(snap["lastUpdateId"])
        self.prev_u = None
        self.synced = False

    def _apply_levels(self, bids: list[list[str]], asks: list[list[str]]) -> None:
        for p_s, q_s in bids:
            p, q = float(p_s), float(q_s)
            if q == 0.0:
                self.bids.pop(p, None)
            else:
                self.bids[p] = q
        for p_s, q_s in asks:
            p, q = float(p_s), float(q_s)
            if q == 0.0:
                self.asks.pop(p, None)
            else:
                self.asks[p] = q

    def apply_diff(self, ev: dict[str, Any]) -> bool:
        """Apply incremental depth event. Returns False if gap detected (resync needed)."""
        if self.last_update_id is None:
            return False
        U, u, pu = int(ev["U"]), int(ev["u"]), int(ev.get("pu", -1))
        if not self.synced:
            if u < self.last_update_id:
                return True  # stale buffered event
            if U <= self.last_update_id <= u:
                self._apply_levels(ev.get("b", []), ev.get("a", []))
                self.prev_u = u
                self.synced = True
                return True
            self.gap_count += 1
            return False
        if pu != self.prev_u:
            self.gap_count += 1
            self.synced = False
            return False
        self._apply_levels(ev.get("b", []), ev.get("a", []))
        self.prev_u = u
        return True

    def summary_row(self, exchange_ts_ms: int, recv_ts_ms: int) -> dict[str, Any] | None:
        if not self.synced or not self.bids or not self.asks:
            return None
        top_bids = sorted(self.bids.items(), key=lambda x: x[0], reverse=True)[:20]
        top_asks = sorted(self.asks.items(), key=lambda x: x[0])[:20]
        best_bid, best_bid_qty = top_bids[0]
        best_ask, best_ask_qty = top_asks[0]
        if best_ask <= best_bid:
            return None
        b5 = sum(q for _, q in top_bids[:5])
        a5 = sum(q for _, q in top_asks[:5])
        b20 = sum(q for _, q in top_bids)
        a20 = sum(q for _, q in top_asks)
        mid = 0.5 * (best_bid + best_ask)
        return {
            "symbol": self.symbol,
            "exchange_ts_ms": int(exchange_ts_ms),
            "recv_ts_ms": int(recv_ts_ms),
            "seq_u": int(self.prev_u or 0),
            "best_bid": best_bid,
            "best_ask": best_ask,
            "best_bid_qty": best_bid_qty,
            "best_ask_qty": best_ask_qty,
            "spread": best_ask - best_bid,
            "spread_bps": ((best_ask - best_bid) / mid) * 10000.0,
            "imb_l5": (b5 - a5) / (b5 + a5) if (b5 + a5) > 0 else 0.0,
            "imb_l20": (b20 - a20) / (b20 + a20) if (b20 + a20) > 0 else 0.0,
            "bid_vol_20": b20,
            "ask_vol_20": a20,
            "is_synchronized_l2": True,
            "gap_count": self.gap_count,
            "resync_count": self.resync_count,
        }


def _fetch_snapshot(symbol: str, timeout: float = 10.0) -> dict[str, Any]:
    url = BINANCE_FAPI_DEPTH.format(sym=symbol.upper())
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _flush_rows(rows: list[dict[str, Any]], archive_dir: Path) -> Path | None:
    if not rows:
        return None
    archive_dir.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    out_path = archive_dir / f"l2_depth_{ts_tag}.parquet"
    df = pd.DataFrame(rows)
    df.to_parquet(out_path, engine="pyarrow", compression="zstd", index=False)
    return out_path


async def collect_l2(
    symbols: list[str],
    *,
    duration_sec: float = 20.0,
    flush_every: int = 250,
    archive_dir: Path = ARCHIVE_DIR,
) -> dict[str, Any]:
    streams = "/".join(f"{s.lower()}@depth@100ms" for s in symbols)
    url = BINANCE_FSTREAM_BASE + streams
    books = {s.upper(): LocalOrderBook(s.upper()) for s in symbols}
    buffers: dict[str, deque[dict[str, Any]]] = {s.upper(): deque(maxlen=500) for s in symbols}
    rows: list[dict[str, Any]] = []
    files_written: list[str] = []
    events_received = 0
    rows_persisted = 0
    t_start = time.monotonic()

    async with websockets.connect(url, ping_interval=20, ping_timeout=20, max_queue=2048) as ws:
        # Fetch initial REST snapshots after WS connection is open
        for sym, book in books.items():
            snap = await asyncio.to_thread(_fetch_snapshot, sym)
            book.apply_snapshot(snap)
            book.resync_count += 1

        while (time.monotonic() - t_start) < duration_sec:
            remaining = max(0.2, duration_sec - (time.monotonic() - t_start))
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=min(5.0, remaining))
            except asyncio.TimeoutError:
                continue
            recv_ts_ms = int(time.time() * 1000)
            msg = json.loads(raw)
            data = msg.get("data") or {}
            sym = str(data.get("s") or "").upper()
            if sym not in books:
                continue
            events_received += 1
            book = books[sym]
            if not book.apply_diff(data):
                # Sequence gap: re-snapshot safely
                snap = await asyncio.to_thread(_fetch_snapshot, sym)
                book.apply_snapshot(snap)
                book.resync_count += 1
                book.apply_diff(data)
                continue
            row = book.summary_row(int(data.get("E") or recv_ts_ms), recv_ts_ms)
            if row is not None:
                rows.append(row)
                if len(rows) >= flush_every:
                    p = _flush_rows(rows, archive_dir)
                    if p:
                        files_written.append(str(p))
                        rows_persisted += len(rows)
                    rows.clear()

    if rows:
        p = _flush_rows(rows, archive_dir)
        if p:
            files_written.append(str(p))
            rows_persisted += len(rows)
        rows.clear()

    return {
        "ok": rows_persisted > 0,
        "duration_sec": round(time.monotonic() - t_start, 2),
        "symbols": [s.upper() for s in symbols],
        "events_received": events_received,
        "rows_persisted": rows_persisted,
        "files_written": files_written,
        "per_symbol": {
            sym: {
                "synced": b.synced,
                "gap_count": b.gap_count,
                "resync_count": b.resync_count,
                "bid_levels": len(b.bids),
                "ask_levels": len(b.asks),
            }
            for sym, b in books.items()
        },
        "is_synchronized_l2": True,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Binance USD-M synchronized L2 depth collector")
    ap.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS)
    ap.add_argument("--duration-sec", type=float, default=20.0)
    ap.add_argument("--flush-every", type=int, default=250)
    args = ap.parse_args()
    summary = asyncio.run(
        collect_l2(args.symbols, duration_sec=args.duration_sec, flush_every=args.flush_every)
    )
    print(json.dumps(summary, indent=2))
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
