"""Canonical Instrument Identity & Atomic Idempotency Guard.

Prevents duplicate analysis, signal generation, candle writes, and learning
events across legacy unprefixed Binance symbols (e.g. BTCUSDT) and canonical
venue keys (e.g. BINANCE_USDM:PERPETUAL:BTCUSDT).

Backed by SQLite WAL with UNIQUE PRIMARY KEY + atomic INSERT OR IGNORE.
"""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import sqlite3
import threading
from typing import Any

from app.core.universal_intelligence_engine import DB_PATH

_INIT_LOCK = threading.Lock()
_INITIALIZED_PATHS: set[str] = set()

DEDUP_VERSION = "canonical-dedup-v1.0.0"

EXCHANGE_PREFIXES = (
    "BINANCE_USDM:",
    "BINANCE_SPOT:",
    "BYBIT:",
    "BITGET:",
    "KUCOIN:",
    "GATEIO:",
    "MEXC:",
    "HYPERLIQUID:",
    "OKX:",
    "DERIBIT:",
    "BINGX:",
    "KRAKEN:",
)


def to_canonical_venue_key(
    symbol: str,
    *,
    exchange: str = "BINANCE_USDM",
    market_type: str = "PERPETUAL",
) -> str:
    """Normalize legacy or prefixed symbols into a single canonical venue_key."""
    s = (symbol or "").strip().upper()
    if not s:
        raise ValueError("Empty symbol cannot be canonicalized")
    for prefix in EXCHANGE_PREFIXES:
        if s.startswith(prefix):
            return s
    ex = (exchange or "BINANCE_USDM").strip().upper()
    mt = (market_type or "PERPETUAL").strip().upper()
    return f"{ex}:{mt}:{s}"


def init_idempotency_table(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cf_canonical_idempotency_keys (
            event_scope TEXT NOT NULL,
            venue_key TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            decision_bucket TEXT NOT NULL,
            payload_hash TEXT NOT NULL DEFAULT '',
            created_at_utc TEXT NOT NULL,
            PRIMARY KEY (event_scope, venue_key, timeframe, decision_bucket)
        )
        """
    )


def claim_event_once(
    event_scope: str,
    symbol: str,
    timeframe: str,
    decision_bucket: str,
    *,
    exchange: str = "BINANCE_USDM",
    market_type: str = "PERPETUAL",
    payload_hash: str = "",
    db_path: Path | str | None = None,
) -> tuple[bool, str]:
    """Atomically claim an event key exactly once.

    Returns (claimed_new, canonical_venue_key).
    - True  -> first time this canonical event was seen; safe to process/write.
    - False -> duplicate across legacy/canonical/concurrent/restart path; skip.
    """
    vk = to_canonical_venue_key(symbol, exchange=exchange, market_type=market_type)
    scope = event_scope.strip().upper()
    tf = timeframe.strip().upper()
    bucket = str(decision_bucket).strip()
    now_utc = datetime.now(UTC).isoformat()

    target = str(Path(db_path or DB_PATH).resolve())
    with _INIT_LOCK:
        if target not in _INITIALIZED_PATHS:
            init_conn = sqlite3.connect(target, timeout=15.0)
            try:
                init_idempotency_table(init_conn)
                init_conn.commit()
                _INITIALIZED_PATHS.add(target)
            finally:
                init_conn.close()

    conn = sqlite3.connect(target, timeout=15.0)
    try:
        conn.execute("PRAGMA busy_timeout=10000")
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO cf_canonical_idempotency_keys
            (event_scope, venue_key, timeframe, decision_bucket, payload_hash, created_at_utc)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (scope, vk, tf, bucket, payload_hash, now_utc),
        )
        conn.commit()
        return cur.rowcount == 1, vk
    finally:
        conn.close()


def count_idempotency_keys(db_path: Path | str | None = None) -> dict[str, Any]:
    path = Path(db_path or DB_PATH)
    if not path.exists():
        return {"total": 0, "by_scope": {}}
    conn = sqlite3.connect(str(path), timeout=5.0)
    try:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cf_canonical_idempotency_keys'"
        ).fetchone()
        if not exists:
            return {"total": 0, "by_scope": {}}
        rows = conn.execute(
            "SELECT event_scope, COUNT(*) FROM cf_canonical_idempotency_keys GROUP BY event_scope"
        ).fetchall()
        by_scope = {str(s): int(c) for s, c in rows}
        return {"total": sum(by_scope.values()), "by_scope": by_scope}
    finally:
        conn.close()
