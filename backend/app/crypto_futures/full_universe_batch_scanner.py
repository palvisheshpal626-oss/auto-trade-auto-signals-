"""Zero-Limit Category-Aware Full-Universe Batch Scanner (default batch_size=100).

Design invariants:
- NO artificial total-universe cap (scales from hundreds to 15,000+ instruments when providers supply them).
- Logical batch size is at least 100 (100, 200, 500, or 1000) unless fewer remain/exist in category.
- Persistent cursor in SQLite (`cf_full_scan_state`): never restarts at index 0 before completing the current cycle
  unless explicitly reset. Automatically starts the next cycle when one completes.
- Bulk SQLite read per batch (zero per-symbol connection churn, zero fabricated prices or probabilities).
- Safety locks immutable (`shadow_mode=true`, `execution_allowed=false`).
"""
from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
import time
from typing import Any
import uuid

from app.core.universal_intelligence_engine import (
    DB_PATH,
    SAFETY_LOCK,
    _is_fx_metals_market_closed,
    discover_eligible_universe,
)

SCANNER_VERSION = "full-universe-batch-v1.0.0"
SUPPORTED_CATEGORIES = (
    "ALL MARKETS",
    "ALL CRYPTO",
    "CRYPTO SPOT",
    "CRYPTO FUTURES",
    "CRYPTO OPTIONS",
    "FOREX",
    "STOCKS",
    "FUTURES & OPTIONS",
    "METALS",
    "COMMODITIES",
    "INDICES",
    "CUSTOM WATCHLIST",
)
ALLOWED_BATCH_SIZES = (100, 200, 500, 1000)
ALLOWED_DURATION_MODES = ("1H", "3H", "6H", "10H", "24H", "UNLIMITED")

_EQUITY_PREFIXES = (
    "MSTR", "NVDA", "TSLA", "META", "GOOGL", "AAPL", "MSFT", "AMZN", "AMD",
    "COIN", "SOXL", "SOXS", "QQQ", "SPY", "EWY", "KORU", "SAMSUNG", "SKHY",
    "SNDK", "MU", "SPCX", "CRCL", "ANT",
)
_COMMODITY_PREFIXES = ("CL", "BZ", "NG", "WTI", "BRENT")
_METAL_SYMS = ("XAUUSD", "XAGUSD", "XAUUSDT", "XAGUSDT", "XPTUSD", "XPDUSD")
_FOREX_SYMS = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD")


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    Path(db_path or DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path or DB_PATH), timeout=10.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.row_factory = sqlite3.Row
    return conn


def ensure_scanner_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS cf_full_scan_state (
            session_id TEXT PRIMARY KEY,
            category TEXT NOT NULL DEFAULT 'ALL MARKETS',
            duration_mode TEXT NOT NULL DEFAULT 'UNLIMITED',
            status TEXT NOT NULL DEFAULT 'IDLE',
            batch_size INTEGER NOT NULL DEFAULT 100,
            current_batch INTEGER NOT NULL DEFAULT 0,
            total_batches INTEGER NOT NULL DEFAULT 0,
            cursor_index INTEGER NOT NULL DEFAULT 0,
            total_eligible INTEGER NOT NULL DEFAULT 0,
            completed_in_cycle INTEGER NOT NULL DEFAULT 0,
            failed_in_cycle INTEGER NOT NULL DEFAULT 0,
            closed_in_cycle INTEGER NOT NULL DEFAULT 0,
            unavailable_in_cycle INTEGER NOT NULL DEFAULT 0,
            qualified_count INTEGER NOT NULL DEFAULT 0,
            buy_count INTEGER NOT NULL DEFAULT 0,
            sell_count INTEGER NOT NULL DEFAULT 0,
            wait_count INTEGER NOT NULL DEFAULT 0,
            cycle_number INTEGER NOT NULL DEFAULT 1,
            elapsed_ms REAL NOT NULL DEFAULT 0.0,
            markets_per_sec REAL NOT NULL DEFAULT 0.0,
            eta_seconds REAL,
            last_batch_symbols_json TEXT,
            started_at_utc TEXT NOT NULL,
            updated_at_utc TEXT NOT NULL
        );
        """
    )
    conn.commit()


def classify_instrument_category(symbol: str) -> str:
    raw = symbol.upper()
    # Support canonical venue_key format: EXCHANGE:MARKET_TYPE:SYMBOL
    if raw.count(":") >= 2:
        _ex, mtype, sym_part = raw.split(":", 2)
        if mtype == "SPOT":
            return "CRYPTO SPOT"
        if mtype == "OPTION":
            return "CRYPTO OPTIONS"
        s = sym_part
    else:
        s = raw
    if s in _FOREX_SYMS:
        return "FOREX"
    if s in _METAL_SYMS:
        return "METALS"
    base = s.replace("USDT", "").replace("USDC", "").replace("BUSD", "").replace("-USD", "").replace("_USDT", "")
    if base in _COMMODITY_PREFIXES:
        return "COMMODITIES"
    if base in _EQUITY_PREFIXES or base.startswith("SKHYNIX"):
        return "STOCKS"
    if s.endswith(("USDT", "USDC", "BUSD", "-USD", "USDTM", "USDM", "USD")):
        return "CRYPTO FUTURES"
    return "OTHER"


def filter_universe_by_category(symbols: list[str], category: str) -> list[str]:
    cat = category.upper()
    if cat in ("ALL MARKETS", "CUSTOM WATCHLIST"):
        return list(symbols)
    if cat == "ALL CRYPTO":
        return [s for s in symbols if classify_instrument_category(s) in ("CRYPTO FUTURES", "CRYPTO SPOT", "CRYPTO OPTIONS")]
    if cat == "FUTURES & OPTIONS":
        return [s for s in symbols if classify_instrument_category(s) in ("CRYPTO FUTURES", "CRYPTO OPTIONS")]
    return [s for s in symbols if classify_instrument_category(s) == cat]


def _normalize_batch_size(batch_size: int) -> int:
    bs = int(batch_size)
    if bs < 100:
        return 100
    return bs


def _load_bulk_market_map(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    out: dict[str, dict[str, Any]] = {}
    if "cf_stage_a_quotes" in tables:
        for r in conn.execute(
            "SELECT symbol, mark_price, bid, ask, spread_bps, quote_volume_24h, funding_rate_bps, updated_at_utc "
            "FROM cf_stage_a_quotes"
        ).fetchall():
            out[str(r["symbol"]).upper()] = {
                "mark_price": r["mark_price"],
                "spread_bps": r["spread_bps"],
                "funding_rate_bps": r["funding_rate_bps"],
                "quote_volume_24h": r["quote_volume_24h"],
                "top_direction": "WAIT",
                "analyzed_at_utc": None,
            }
    if "cf_symbol_analyses" in tables:
        for r in conn.execute(
            "SELECT symbol, mark_price, spread_bps, funding_rate_bps, top_direction, market_regime, analyzed_at_utc "
            "FROM cf_symbol_analyses"
        ).fetchall():
            s = str(r["symbol"]).upper()
            cur = out.get(s, {})
            cur.update({
                "mark_price": cur.get("mark_price") or r["mark_price"],
                "spread_bps": cur.get("spread_bps") if cur.get("spread_bps") is not None else r["spread_bps"],
                "funding_rate_bps": cur.get("funding_rate_bps") if cur.get("funding_rate_bps") is not None else r["funding_rate_bps"],
                "top_direction": str(r["top_direction"] or "WAIT").upper(),
                "market_regime": r["market_regime"],
                "analyzed_at_utc": r["analyzed_at_utc"],
            })
            out[s] = cur
    if "cf_multi_exchange_tickers" in tables:
        for r in conn.execute(
            "SELECT ticker_key, mark_price, spread_bps, funding_rate_bps, volume_24h_usd, updated_at_utc "
            "FROM cf_multi_exchange_tickers"
        ).fetchall():
            out[str(r["ticker_key"]).upper()] = {
                "mark_price": r["mark_price"],
                "spread_bps": r["spread_bps"],
                "funding_rate_bps": r["funding_rate_bps"],
                "quote_volume_24h": r["volume_24h_usd"],
                "top_direction": "WAIT",
                "analyzed_at_utc": r["updated_at_utc"],
            }
    return out


def start_full_scan(
    *,
    category: str = "ALL MARKETS",
    batch_size: int = 100,
    duration_mode: str = "UNLIMITED",
    restart: bool = False,
    db_path: Path | str | None = None,
    universe_override: list[str] | None = None,
) -> dict[str, Any]:
    cat = category.upper() if category.upper() in SUPPORTED_CATEGORIES else "ALL MARKETS"
    bs = _normalize_batch_size(batch_size)
    dur = duration_mode.upper() if duration_mode.upper() in ALLOWED_DURATION_MODES else "UNLIMITED"
    full_u = list(universe_override) if universe_override is not None else discover_eligible_universe(db_path=db_path)
    eligible = filter_universe_by_category(full_u, cat)
    total = len(eligible)
    total_batches = max(1, (total + bs - 1) // bs) if total > 0 else 0
    now = _now_iso()

    conn = _connect(db_path)
    try:
        ensure_scanner_schema(conn)
        existing = conn.execute("SELECT * FROM cf_full_scan_state WHERE session_id='PRIMARY_FULL_SCAN'").fetchone()
        if existing and not restart and existing["category"] == cat and existing["cursor_index"] < total:
            conn.execute(
                "UPDATE cf_full_scan_state SET status='RUNNING', batch_size=?, duration_mode=?, total_eligible=?, total_batches=?, updated_at_utc=? WHERE session_id='PRIMARY_FULL_SCAN'",
                (bs, dur, total, total_batches, now),
            )
        else:
            conn.execute(
                "INSERT INTO cf_full_scan_state "
                "(session_id, category, duration_mode, status, batch_size, current_batch, total_batches, cursor_index, "
                "total_eligible, completed_in_cycle, failed_in_cycle, closed_in_cycle, unavailable_in_cycle, "
                "qualified_count, buy_count, sell_count, wait_count, cycle_number, elapsed_ms, markets_per_sec, "
                "eta_seconds, last_batch_symbols_json, started_at_utc, updated_at_utc) "
                "VALUES ('PRIMARY_FULL_SCAN',?,?,'RUNNING',?,0,?,0,?,0,0,0,0,0,0,0,0,1,0.0,0.0,NULL,'[]',?,?) "
                "ON CONFLICT(session_id) DO UPDATE SET category=excluded.category, duration_mode=excluded.duration_mode, "
                "status='RUNNING', batch_size=excluded.batch_size, current_batch=0, total_batches=excluded.total_batches, "
                "cursor_index=0, total_eligible=excluded.total_eligible, completed_in_cycle=0, failed_in_cycle=0, "
                "closed_in_cycle=0, unavailable_in_cycle=0, qualified_count=0, buy_count=0, sell_count=0, wait_count=0, "
                "cycle_number=1, elapsed_ms=0.0, markets_per_sec=0.0, eta_seconds=NULL, last_batch_symbols_json='[]', "
                "started_at_utc=excluded.started_at_utc, updated_at_utc=excluded.updated_at_utc",
                (cat, dur, bs, total_batches, total, now, now),
            )
        conn.commit()
        row = dict(conn.execute("SELECT * FROM cf_full_scan_state WHERE session_id='PRIMARY_FULL_SCAN'").fetchone())
        row["moti_message"] = f"Hi Vishesh! Full {cat.lower()} scanning started ({total} eligible instruments, batch size {bs})."
        row["safety_lock"] = dict(SAFETY_LOCK)
        return row
    finally:
        conn.close()


def run_next_batch(
    *,
    db_path: Path | str | None = None,
    universe_override: list[str] | None = None,
) -> dict[str, Any]:
    """Process the next logical batch (>=100 markets unless fewer remain), persisting cursor across cycles."""
    t0 = time.perf_counter()
    conn = _connect(db_path)
    try:
        ensure_scanner_schema(conn)
        st = conn.execute("SELECT * FROM cf_full_scan_state WHERE session_id='PRIMARY_FULL_SCAN'").fetchone()
        if not st:
            start_full_scan(db_path=db_path, universe_override=universe_override)
            st = conn.execute("SELECT * FROM cf_full_scan_state WHERE session_id='PRIMARY_FULL_SCAN'").fetchone()
        state = dict(st)
        if state["status"] in ("PAUSED", "STOPPED"):
            return {"skipped": True, "reason": state["status"], "state": state, "safety_lock": dict(SAFETY_LOCK)}

        cat = state["category"]
        bs = _normalize_batch_size(state["batch_size"])
        full_u = list(universe_override) if universe_override is not None else discover_eligible_universe(db_path=db_path)
        eligible = filter_universe_by_category(full_u, cat)
        total = len(eligible)
        total_batches = max(1, (total + bs - 1) // bs) if total > 0 else 0

        cur = int(state["cursor_index"])
        cycle = int(state["cycle_number"])
        completed = int(state["completed_in_cycle"])
        closed_cnt = int(state["closed_in_cycle"])
        unavail_cnt = int(state["unavailable_in_cycle"])
        wait_cnt = int(state["wait_count"])
        cur_batch = int(state["current_batch"])

        if cur >= total and total > 0:
            cur = 0
            cur_batch = 0
            completed = 0
            closed_cnt = 0
            unavail_cnt = 0
            wait_cnt = 0
            cycle += 1

        batch = eligible[cur : cur + bs]
        bmap = _load_bulk_market_map(conn)
        fx_closed = _is_fx_metals_market_closed()
        b_ok = b_closed = b_unavail = b_wait = 0
        for sym in batch:
            mcat = classify_instrument_category(sym)
            # Strict venue isolation: NEVER substitute Binance data for Bybit/Bitget/KuCoin/Hyperliquid/MEXC/Gate.io!
            if sym.count(":") >= 2:
                ex_name, _mt, raw_sym = sym.split(":", 2)
                info = bmap.get(f"{ex_name}:{raw_sym}") or (bmap.get(raw_sym) if ex_name == "BINANCE" else None)
            else:
                info = bmap.get(sym)
            if mcat in ("FOREX", "METALS") and (not info or not info.get("mark_price")):
                if fx_closed:
                    b_closed += 1
                else:
                    b_unavail += 1
                b_wait += 1
            elif info and info.get("mark_price"):
                b_ok += 1
                b_wait += 1
            else:
                b_unavail += 1
                b_wait += 1

        new_cur = cur + len(batch)
        new_batch = cur_batch + (1 if batch else 0)
        completed = 0  # This loop only checks ticker availability.
        closed_cnt += b_closed
        unavail_cnt += b_unavail
        wait_cnt += b_wait
        batch_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        total_elapsed_ms = round(float(state["elapsed_ms"]) + batch_ms, 2)
        total_processed = new_cur
        mps = 0.0
        remaining = max(0, total - new_cur)
        eta = None
        cycle_complete = new_cur >= total and total > 0

        moti_msg = None
        if cycle_complete:
            moti_msg = f"Hi Vishesh! Availability check cycle {cycle} complete ({total}/{total} eligible {cat.lower()} markets accounted for)."
        elif new_cur % 500 == 0 or new_cur == total:
            moti_msg = f"Hi Vishesh! I have checked availability for {new_cur} out of {total} eligible {cat.lower()} markets."

        conn.execute(
            "UPDATE cf_full_scan_state SET current_batch=?, total_batches=?, cursor_index=?, total_eligible=?, "
            "completed_in_cycle=?, closed_in_cycle=?, unavailable_in_cycle=?, wait_count=?, cycle_number=?, "
            "elapsed_ms=?, markets_per_sec=?, eta_seconds=?, last_batch_symbols_json=?, updated_at_utc=? "
            "WHERE session_id='PRIMARY_FULL_SCAN'",
            (
                new_batch, total_batches, new_cur, total, completed, closed_cnt, unavail_cnt, wait_cnt,
                cycle, total_elapsed_ms, mps, eta, json.dumps(batch[:25]), _now_iso(),
            ),
        )
        conn.commit()
        updated = dict(conn.execute("SELECT * FROM cf_full_scan_state WHERE session_id='PRIMARY_FULL_SCAN'").fetchone())
        updated.update({
            "scanner_version": SCANNER_VERSION,
            "batch_processed_count": len(batch),
            "batch_elapsed_ms": batch_ms,
            "markets_remaining": remaining,
            "cycle_complete": cycle_complete,
            "progress_pct": 0.0, "ticker_present_in_batch": b_ok,
            "cursor_progress_pct": round(100.0 * new_cur / max(1, total), 2),
            "moti_message": moti_msg,
            "safety_lock": dict(SAFETY_LOCK),
        })
        return updated
    finally:
        conn.close()


def set_scan_status(status: str, db_path: Path | str | None = None) -> dict[str, Any]:
    st = status.upper()
    if st not in ("RUNNING", "PAUSED", "STOPPED"):
        raise ValueError(f"Unsupported status: {status}")
    conn = _connect(db_path)
    try:
        ensure_scanner_schema(conn)
        conn.execute("UPDATE cf_full_scan_state SET status=?, updated_at_utc=? WHERE session_id='PRIMARY_FULL_SCAN'", (st, _now_iso()))
        conn.commit()
        row = conn.execute("SELECT * FROM cf_full_scan_state WHERE session_id='PRIMARY_FULL_SCAN'").fetchone()
        return {"ok": True, "status": st, "state": dict(row) if row else None}
    finally:
        conn.close()


def get_full_scan_status(db_path: Path | str | None = None) -> dict[str, Any]:
    conn = _connect(db_path)
    try:
        ensure_scanner_schema(conn)
        row = conn.execute("SELECT * FROM cf_full_scan_state WHERE session_id='PRIMARY_FULL_SCAN'").fetchone()
        if not row:
            return {"scanner_version": SCANNER_VERSION, "status": "IDLE", "supported_categories": list(SUPPORTED_CATEGORIES), "safety_lock": dict(SAFETY_LOCK)}
        d = dict(row)
        total = max(1, int(d["total_eligible"]))
        d.update(progress_pct=0.0, markets_per_sec=0.0, completed_in_cycle=0, eta_seconds=None)
        d["cursor_progress_pct"] = round(100.0 * int(d["cursor_index"]) / total, 2)
        d["markets_remaining"] = max(0, int(d["total_eligible"]) - int(d["cursor_index"]))
        d["supported_categories"] = list(SUPPORTED_CATEGORIES)
        d["safety_lock"] = dict(SAFETY_LOCK)
        return d
    finally:
        conn.close()
