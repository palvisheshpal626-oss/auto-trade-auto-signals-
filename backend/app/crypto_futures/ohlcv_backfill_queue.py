"""Persistent Multi-Exchange H1 OHLCV Backfill Queue.

Seeds every eligible contract from `cf_multi_exchange_instruments` across
the 6 non-Binance OHLCV-enabled futures exchanges into `cf_ohlcv_backfill_queue`,
tracks PENDING / DONE / FAILED / SKIPPED status, and processes rate-limit-safe
batches into `cf_multi_exchange_candles` with resume-on-restart safety.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
import sqlite3
import time
from typing import Any

from app.core.universal_intelligence_engine import DB_PATH
from app.crypto_futures.multi_exchange_ohlcv_adapter import fetch_venue_h1_candles

SUPPORTED_EXCHANGES = ("BINANCE", "BYBIT", "BITGET", "KUCOIN", "GATEIO", "MEXC", "HYPERLIQUID")
QUEUE_VERSION = "ohlcv-queue-v1.0.0"


def _connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    Path(db_path or DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path or DB_PATH), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def init_queue_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS cf_ohlcv_backfill_queue (
            venue_key TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            exchange TEXT NOT NULL,
            symbol TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',
            attempts INTEGER NOT NULL DEFAULT 0,
            candle_count INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            updated_at_utc TEXT NOT NULL,
            PRIMARY KEY (venue_key, timeframe)
        );
        CREATE TABLE IF NOT EXISTS cf_multi_exchange_candles (
            venue_key TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            open_time_ms INTEGER NOT NULL,
            open REAL NOT NULL,
            high REAL NOT NULL,
            low REAL NOT NULL,
            close REAL NOT NULL,
            volume REAL NOT NULL,
            updated_at_utc TEXT NOT NULL,
            PRIMARY KEY (venue_key, timeframe, open_time_ms)
        );
        """
    )


def seed_backfill_queue(timeframe: str = "H1", db_path: Path | str | None = None) -> dict[str, Any]:
    """Ensure every eligible contract across supported exchanges is in the persistent queue."""
    conn = _connect(db_path)
    now = datetime.now(UTC).isoformat()
    try:
        if timeframe.upper() != "H1":
            raise ValueError("Only H1 candles supported by this queue")
        init_queue_schema(conn)
        boundary = int(time.time() // 3600) * 3600000
        existing_candles = {
            r[0]: int(r[1])
            for r in conn.execute(
                "SELECT venue_key, COUNT(*) FROM cf_multi_exchange_candles WHERE timeframe = ? AND open_time_ms BETWEEN ? AND ? GROUP BY venue_key",
                (timeframe.upper(), boundary-50*3600000, boundary-3600000),
            ).fetchall()
        }
        placeholders = ",".join("?" for _ in SUPPORTED_EXCHANGES)
        rows = conn.execute(
            f"""
            SELECT venue_key, UPPER(exchange), symbol
            FROM cf_multi_exchange_instruments
            WHERE UPPER(exchange) IN ({placeholders})
            AND (UPPER(exchange) != 'BINANCE' OR market_type='PERPETUAL')
            AND market_type NOT IN ('SPOT','OPTION','TRADIFI_PERPETUAL')
            """,
            SUPPORTED_EXCHANGES,
        ).fetchall()

        inserted = 0
        for vk, ex, sym in rows:
            cnt = existing_candles.get(vk, 0)
            st = "DONE" if cnt >= 50 else "PENDING"
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO cf_ohlcv_backfill_queue
                (venue_key, timeframe, exchange, symbol, status, attempts, candle_count, last_error, updated_at_utc)
                VALUES (?, ?, ?, ?, ?, 0, ?, '', ?)
                """,
                (vk, timeframe.upper(), ex, sym, st, cnt, now),
            )
            inserted += cur.rowcount
            if cnt < 50:
                conn.execute("""UPDATE cf_ohlcv_backfill_queue SET status='PENDING', attempts=0
                    WHERE venue_key=? AND timeframe=? AND status='DONE'""", (vk,timeframe.upper()))
            if cnt >= 50:
                conn.execute(
                    "UPDATE cf_ohlcv_backfill_queue SET status='DONE', candle_count=?, updated_at_utc=? "
                    "WHERE venue_key=? AND timeframe=? AND status!='DONE'",
                    (cnt, now, vk, timeframe.upper()),
                )
        conn.commit()
        return get_queue_status(timeframe=timeframe, db_path=db_path) | {"newly_seeded": inserted}
    finally:
        conn.close()


def get_queue_status(timeframe: str = "H1", db_path: Path | str | None = None) -> dict[str, Any]:
    conn = _connect(db_path)
    try:
        init_queue_schema(conn)
        by_status = {
            str(s): int(c)
            for s, c in conn.execute(
                "SELECT status, COUNT(*) FROM cf_ohlcv_backfill_queue WHERE timeframe=? GROUP BY status",
                (timeframe.upper(),),
            ).fetchall()
        }
        total_rows, distinct_contracts = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT venue_key) FROM cf_multi_exchange_candles WHERE timeframe=?",
            (timeframe.upper(),),
        ).fetchone()
        return {
            "queue_version": QUEUE_VERSION,
            "timeframe": timeframe.upper(),
            "queue_total": sum(by_status.values()),
            "by_status": by_status,
            "candle_rows": int(total_rows or 0),
            "distinct_contracts": int(distinct_contracts or 0),
        }
    finally:
        conn.close()


def process_backfill_batch(
    batch_size: int = 180,
    max_workers: int = 12,
    timeframe: str = "H1",
    limit_candles: int = 100,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Process one round-robin rate-limit-safe batch from the persistent queue."""
    if timeframe.upper() != "H1" or batch_size < 1:
        raise ValueError("Positive batch size and H1 required")
    conn = _connect(db_path)
    try:
        init_queue_schema(conn)
        per_ex = max(1, batch_size // len(SUPPORTED_EXCHANGES))
        targets: list[tuple[str, str, str]] = []
        for ex in SUPPORTED_EXCHANGES:
            rows = conn.execute(
                """
                SELECT venue_key, exchange, symbol
                FROM cf_ohlcv_backfill_queue
                WHERE timeframe=? AND exchange=? AND (status='PENDING' OR
                    (status IN ('RETRY','FAILED') AND attempts < 4
                     AND julianday(updated_at_utc) < julianday('now','-5 minutes')))
                ORDER BY attempts ASC, venue_key ASC
                LIMIT ?
                """,
                (timeframe.upper(), ex, per_ex),
            ).fetchall()
            targets.extend((vk, e, s) for vk, e, s in rows)
    finally:
        conn.close()

    targets = targets[:batch_size]
    if not targets:
        return {"processed": 0, "ok": 0, "failed": 0, "inserted_candles": 0, **get_queue_status(timeframe, db_path)}

    t0 = time.perf_counter()
    candle_rows: list[tuple[Any, ...]] = []
    status_updates: list[tuple[Any, ...]] = []
    ok = 0
    failed = 0
    now = datetime.now(UTC).isoformat()

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {
            pool.submit(fetch_venue_h1_candles, ex, sym, limit_candles): (vk, ex, sym)
            for vk, ex, sym in targets
        }
        for fut in as_completed(futs):
            vk, ex, sym = futs[fut]
            try:
                import math
                boundary = int(time.time() // 3600) * 3600000
                candles = [r for r in fut.result() if r["t"] < boundary]
                for r in candles:
                    if (r["t"] % 3600000 or not all(math.isfinite(r[k]) for k in "ohlcv")
                            or not 0 < r["l"] <= min(r["o"],r["c"]) <= max(r["o"],r["c"]) <= r["h"]
                            or r["v"] < 0):
                        raise ValueError("Invalid OHLCV")
                if len({r["t"] for r in candles}) != len(candles):
                    raise ValueError("Duplicate candle")
                if candles:
                    for cnd in candles:
                        candle_rows.append(
                            (vk, timeframe.upper(), int(cnd["t"]), cnd["o"], cnd["h"], cnd["l"], cnd["c"], cnd["v"], now)
                        )
                    ready = [r["t"] for r in candles[-50:]] == list(range(boundary-50*3600000,boundary,3600000))
                    st = "DONE" if ready else "RETRY"
                    status_updates.append((st, len(candles), "" if ready else "INCOMPLETE_OR_STALE", now, vk, timeframe.upper()))
                    ok += int(ready)
                    failed += int(not ready)
                else:
                    status_updates.append(("FAILED", 0, "EMPTY_RESPONSE", now, vk, timeframe.upper()))
                    failed += 1
            except Exception as exc:
                status_updates.append(("FAILED", 0, str(exc)[:180], now, vk, timeframe.upper()))
                failed += 1

    conn = _connect(db_path)
    try:
        if candle_rows:
            conn.executemany(
                "INSERT OR REPLACE INTO cf_multi_exchange_candles "
                "(venue_key, timeframe, open_time_ms, open, high, low, close, volume, updated_at_utc) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                candle_rows,
            )
        conn.executemany(
            """
            UPDATE cf_ohlcv_backfill_queue
            SET status=?, attempts=attempts+1, candle_count=?, last_error=?, updated_at_utc=?
            WHERE venue_key=? AND timeframe=?
            """,
            status_updates,
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "processed": len(targets),
        "ok": ok,
        "failed": failed,
        "inserted_candles": len(candle_rows),
        "elapsed_s": round(time.perf_counter() - t0, 2),
        **get_queue_status(timeframe, db_path),
    }


def run_public_scanner(duration_hours=0, batch_size=100, db_path=DB_PATH):
    """Single local public-data worker. Zero duration runs until stopped."""
    import json
    import logging
    import socket
    from logging.handlers import RotatingFileHandler
    from app.crypto_futures.multi_exchange_crypto_discovery import discover_multi_exchange_crypto
    from app.crypto_futures.multi_exchange_stage_b_analyzer import run_multi_exchange_stage_b_analysis

    if duration_hours not in (0, 1, 3, 6, 10, 24) or batch_size not in (100, 200, 500, 1000):
        raise ValueError("Unsupported scan duration or batch")
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with socket.socket() as guard:
        guard.bind(("127.0.0.1", 49372))
        log = logging.getLogger("public_h1_scanner")
        log.setLevel(logging.INFO)
        handler = RotatingFileHandler(path.with_suffix(".public.log"), maxBytes=2000000, backupCount=3)
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        log.addHandler(handler)
        started = time.monotonic()
        refresh = analyze = 0
        try:
            while not duration_hours or time.monotonic() - started < duration_hours*3600:
                try:
                    if time.monotonic() >= refresh:
                        report = discover_multi_exchange_crypto(db_path=path)
                        log.info("discovery %s", report["total_venue_instruments"])
                        log.info("queue %s", seed_backfill_queue(db_path=path))
                        refresh = time.monotonic() + 3600
                    if time.monotonic() >= analyze:
                        log.info("analysis %s", json.dumps(run_multi_exchange_stage_b_analysis(db_path=path)))
                        analyze = time.monotonic() + 60
                    result = process_backfill_batch(batch_size=batch_size, max_workers=3, db_path=path)
                    log.info("backfill %s", result)
                    time.sleep(10 if result["processed"] else 60)
                except Exception as exc:
                    log.warning("cycle failed %s", type(exc).__name__)
                    time.sleep(60)
        finally:
            log.removeHandler(handler)
            handler.close()


if __name__ == "__main__":
    run_public_scanner()
