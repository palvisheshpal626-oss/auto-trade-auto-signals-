"""Real-Time Binance USD-M WebSocket Paper-Position Monitor (DATA_ONLY)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

import websockets

ROOT = Path(r"E:\AI tool for tr")
SQLITE_PATH = ROOT / "data" / "sqlite" / "trading_system.db"
WS_URL = (
    "wss://fstream.binance.com/stream?streams="
    "ethusdt@bookTicker/btcusdt@bookTicker/ethusdt@aggTrade/btcusdt@aggTrade"
)


def _persist_ws_status(conn: sqlite3.Connection, stats: dict) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shadow_ws_status (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_ticker_events INTEGER NOT NULL,
            agg_trade_events INTEGER NOT NULL,
            eth_best_bid REAL,
            eth_best_ask REAL,
            btc_best_bid REAL,
            btc_best_ask REAL,
            duration_sec REAL NOT NULL,
            recorded_at_utc TEXT NOT NULL
        )
    """)
    conn.execute(
        """INSERT INTO shadow_ws_status
           (book_ticker_events, agg_trade_events, eth_best_bid, eth_best_ask,
            btc_best_bid, btc_best_ask, duration_sec, recorded_at_utc)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            stats["book_ticker_events"], stats["agg_trade_events"],
            stats.get("eth_best_bid"), stats.get("eth_best_ask"),
            stats.get("btc_best_bid"), stats.get("btc_best_ask"),
            stats["duration_sec"], datetime.now(UTC).isoformat(),
        ),
    )
    conn.commit()


async def run_ws(duration_sec: int) -> dict:
    stats = {
        "book_ticker_events": 0,
        "agg_trade_events": 0,
        "eth_best_bid": None,
        "eth_best_ask": None,
        "btc_best_bid": None,
        "btc_best_ask": None,
        "duration_sec": 0.0,
    }
    t0 = time.monotonic()
    async with websockets.connect(WS_URL, ping_interval=20, open_timeout=10) as ws:
        while (time.monotonic() - t0) < duration_sec:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
            except asyncio.TimeoutError:
                continue
            msg = json.loads(raw)
            stream = msg.get("stream", "")
            data = msg.get("data", {})
            if stream.endswith("@bookTicker"):
                stats["book_ticker_events"] += 1
                sym = data.get("s", "")
                if sym == "ETHUSDT":
                    stats["eth_best_bid"] = float(data["b"])
                    stats["eth_best_ask"] = float(data["a"])
                elif sym == "BTCUSDT":
                    stats["btc_best_bid"] = float(data["b"])
                    stats["btc_best_ask"] = float(data["a"])
            elif stream.endswith("@aggTrade"):
                stats["agg_trade_events"] += 1
    stats["duration_sec"] = round(time.monotonic() - t0, 2)

    conn = sqlite3.connect(str(SQLITE_PATH))
    _persist_ws_status(conn, stats)
    conn.close()
    return stats


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--duration-sec", type=int, default=6)
    args = p.parse_args()
    res = asyncio.run(run_ws(args.duration_sec))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
