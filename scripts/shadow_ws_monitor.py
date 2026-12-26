"""Real-Time Binance USD-M WebSocket Monitor, Cost-Inclusive Risk Accounting,
Virtual Account Reconciliation & Complete Batched Zstd Parquet Archiver (DATA_ONLY).

Diagnosed root cause on wss://fstream.binance.com (2026-12-26):
  - bookTicker and trade streams deliver live events in real time.
  - aggTrade and markPrice@1s returned 0 frames on both combined and single WS URLs;
    we stream live @bookTicker + @trade (and still count @aggTrade if emitted)
    and fetch live markPrice/indexPrice/lastFundingRate via REST /fapi/v1/premiumIndex.

Strictly DATA_ONLY: zero real orders, zero DEMO orders, broker_pnl_delta == 0.0.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sqlite3
import time
import urllib.request
from datetime import UTC, datetime
from decimal import Decimal, ROUND_DOWN
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import websockets

ROOT = Path(r"E:\AI tool for tr")
SQLITE_PATH = ROOT / "data" / "sqlite" / "trading_system.db"
ARCHIVE_DIR = ROOT / "data" / "microstructure_archive"
WS_URL = (
    "wss://fstream.binance.com/stream?streams="
    "ethusdt@bookTicker/btcusdt@bookTicker/"
    "ethusdt@trade/btcusdt@trade/"
    "ethusdt@aggTrade/btcusdt@aggTrade"
)
ARCHIVE_BATCH_SIZE = 2000
DEFAULT_UNCERTAINTY_BUFFER_BPS = Decimal(os.environ.get("SHADOW_UNCERTAINTY_BUFFER_BPS", "2.0"))
WS_PID_FILE = ROOT / "data" / "shadow_ws_monitor.pid"

def _connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(SQLITE_PATH), timeout=15.0)
    conn.execute("PRAGMA busy_timeout=15000")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn

SYMBOL_SPECS: dict[str, dict[str, Decimal]] = {
    "ETHUSDT": {
        "tick_size": Decimal("0.01"),
        "step_size": Decimal("0.001"),
        "min_notional": Decimal("20.0"),
        "entry_fee_bps": Decimal("5.0"),
        "exit_fee_bps": Decimal("5.0"),
        "slippage_bps": Decimal("3.0"),
        "funding_buffer_bps": Decimal("1.0"),
        "leverage": Decimal("1.0"),
    },
    "BTCUSDT": {
        "tick_size": Decimal("0.1"),
        "step_size": Decimal("0.001"),
        "min_notional": Decimal("50.0"),
        "entry_fee_bps": Decimal("5.0"),
        "exit_fee_bps": Decimal("5.0"),
        "slippage_bps": Decimal("2.0"),
        "funding_buffer_bps": Decimal("1.0"),
        "leverage": Decimal("1.0"),
    },
}


def _ensure_tables(conn: sqlite3.Connection) -> None:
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
    ws_cols = {r[1] for r in conn.execute("PRAGMA table_info(shadow_ws_status)").fetchall()}
    for col, ctype in [
        ("trade_events", "INTEGER DEFAULT 0"),
        ("raw_events", "INTEGER DEFAULT 0"),
        ("parsed_events", "INTEGER DEFAULT 0"),
        ("persisted_events", "INTEGER DEFAULT 0"),
        ("filtered_events", "INTEGER DEFAULT 0"),
        ("dropped_events", "INTEGER DEFAULT 0"),
        ("duplicate_events", "INTEGER DEFAULT 0"),
        ("sequence_gaps", "INTEGER DEFAULT 0"),
        ("eth_mark_price", "REAL"),
        ("eth_index_price", "REAL"),
        ("eth_funding_rate", "REAL"),
        ("btc_mark_price", "REAL"),
        ("stream_source", "TEXT"),
    ]:
        if col not in ws_cols:
            conn.execute(f"ALTER TABLE shadow_ws_status ADD COLUMN {col} {ctype}")

    acct_cols = {r[1] for r in conn.execute("PRAGMA table_info(shadow_virtual_accounts)").fetchall()}
    for col, ctype in [
        ("used_margin_usdt", "REAL DEFAULT 0.0"),
        ("free_margin_usdt", "REAL DEFAULT 0.0"),
        ("reserved_risk_usdt", "REAL DEFAULT 0.0"),
        ("max_drawdown_usdt", "REAL DEFAULT 0.0"),
        ("open_positions_count", "INTEGER DEFAULT 0"),
        ("pending_entries_count", "INTEGER DEFAULT 0"),
        ("closed_positions_count", "INTEGER DEFAULT 0"),
    ]:
        if col not in acct_cols:
            conn.execute(f"ALTER TABLE shadow_virtual_accounts ADD COLUMN {col} {ctype}")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS shadow_service_health (
            service_name TEXT PRIMARY KEY,
            pid INTEGER,
            status TEXT NOT NULL,
            connection_state TEXT,
            last_heartbeat_utc TEXT NOT NULL,
            restart_count INTEGER DEFAULT 0,
            detail_json TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shadow_paper_risk_reservations (
            reservation_id TEXT PRIMARY KEY,
            position_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            direction TEXT NOT NULL,
            account_capital_usdt REAL NOT NULL,
            reserved_risk_usdt REAL NOT NULL,
            qty_decimal TEXT NOT NULL,
            entry_price REAL NOT NULL,
            net_rr REAL NOT NULL,
            status TEXT NOT NULL,
            reason TEXT,
            created_at_utc TEXT NOT NULL
        )
    """)
    # Separate additive table: preserves historical gross reservation row untouched
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shadow_paper_risk_accounting (
            position_id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            direction TEXT NOT NULL,
            qty_decimal TEXT NOT NULL,
            entry_price REAL NOT NULL,
            stop_loss REAL NOT NULL,
            gross_risk_usdt REAL NOT NULL,
            entry_fee_usdt REAL NOT NULL,
            est_exit_fee_usdt REAL NOT NULL,
            est_slippage_usdt REAL NOT NULL,
            est_funding_usdt REAL NOT NULL,
            reserved_economic_risk_usdt REAL NOT NULL,
            account_risk_budget_usdt REAL NOT NULL,
            within_budget INTEGER NOT NULL,
            updated_at_utc TEXT NOT NULL
        )
    """)
    conn.commit()


def _upsert_health(
    conn: sqlite3.Connection,
    service_name: str,
    status: str,
    connection_state: str,
    detail: dict[str, Any],
    restart_count: int = 0,
) -> None:
    conn.execute(
        """INSERT INTO shadow_service_health
           (service_name, pid, status, connection_state, last_heartbeat_utc, restart_count, detail_json)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(service_name) DO UPDATE SET
             pid=excluded.pid,
             status=excluded.status,
             connection_state=excluded.connection_state,
             last_heartbeat_utc=excluded.last_heartbeat_utc,
             detail_json=excluded.detail_json""",
        (
            service_name, os.getpid(), status, connection_state,
            datetime.now(UTC).isoformat(), restart_count, json.dumps(detail, default=str),
        ),
    )
    conn.commit()


def _fetch_premium_index(symbol: str) -> dict[str, Any]:
    url = f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={symbol}"
    try:
        with urllib.request.urlopen(url, timeout=6) as resp:
            return json.loads(resp.read().decode())
    except Exception as exc:
        return {"error": str(exc)}


def _floor_step(val: Decimal, step: Decimal) -> Decimal:
    return (val / step).to_integral_value(rounding=ROUND_DOWN) * step


def reconcile_open_positions_and_accounts(
    conn: sqlite3.Connection,
    quotes: dict[str, dict[str, float]],
    funding_rates: dict[str, float | None],
) -> dict[str, Any]:
    """Reconcile cost-inclusive risk accounting & live floating P&L across all 7 virtual accounts.

    Does NOT retroactively rewrite shadow_paper_risk_reservations.
    Always enforces broker_pnl_delta == 0.0.
    """
    now_iso = datetime.now(UTC).isoformat()
    open_rows = conn.execute(
        """SELECT p.position_id, p.campaign_id, p.symbol, p.direction, p.entry_price,
                  p.stop_loss, p.take_profit_1, r.qty_decimal, r.account_capital_usdt
           FROM shadow_paper_positions p
           LEFT JOIN shadow_paper_risk_reservations r ON r.position_id = p.position_id
           WHERE p.state = 'POSITION_OPEN'"""
    ).fetchall()
    pending_count = conn.execute(
        "SELECT COUNT(*) FROM shadow_paper_positions WHERE state = 'ENTRY_PENDING'"
    ).fetchone()[0]
    closed_count = conn.execute(
        "SELECT COUNT(*) FROM shadow_paper_positions WHERE state IN ('POSITION_CLOSED','ECONOMIC_SETTLEMENT','LEARNING_RECONCILIATION')"
    ).fetchone()[0]

    # Reset per-account live aggregations before recomputing from open positions
    acct_state: dict[str, dict[str, float]] = {}
    for row in conn.execute("SELECT account_id, initial_capital_usdt, realized_pnl_usdt, funding_paid_usdt FROM shadow_virtual_accounts").fetchall():
        acct_state[row[0]] = {
            "initial": float(row[1]),
            "realized": float(row[2]),
            "funding": float(row[3]),
            "floating": 0.0,
            "fees": 0.0,
            "used_margin": 0.0,
            "reserved_risk": 0.0,
            "open_cnt": 0,
            "pending_cnt": pending_count if row[0] == "virt-100usdt" else 0,
            "closed_cnt": closed_count if row[0] == "virt-100usdt" else 0,
        }

    accounting_rows: list[dict[str, Any]] = []
    for pos_id, camp_id, sym, direction, entry_p, sl_p, tp_p, qty_str, acct_cap in open_rows:
        if not qty_str:
            continue
        spec = SYMBOL_SPECS.get(sym, SYMBOL_SPECS["ETHUSDT"])
        qty = Decimal(str(qty_str))
        entry_d = Decimal(str(entry_p))
        sl_d = Decimal(str(sl_p))
        acct_cap_d = Decimal(str(acct_cap or 100.0))
        acct_id = f"virt-{int(acct_cap_d)}usdt"
        if acct_id not in acct_state:
            acct_id = "virt-100usdt"

        notional_entry = qty * entry_d
        notional_stop = qty * sl_d
        gross_risk = abs(entry_d - sl_d) * qty
        entry_fee = notional_entry * spec["entry_fee_bps"] / Decimal("10000")
        est_exit_fee = notional_stop * spec["exit_fee_bps"] / Decimal("10000")
        est_slippage = notional_stop * spec["slippage_bps"] / Decimal("10000")
        fr = Decimal(str(abs(funding_rates.get(sym) or 0.0)))
        est_funding = notional_entry * max(fr, spec["funding_buffer_bps"] / Decimal("10000"))
        econ_risk = gross_risk + entry_fee + est_exit_fee + est_slippage + est_funding
        budget = acct_cap_d * Decimal("0.01")
        within_budget = 1 if econ_risk <= budget else 0

        conn.execute(
            """INSERT INTO shadow_paper_risk_accounting
               (position_id, account_id, symbol, direction, qty_decimal, entry_price, stop_loss,
                gross_risk_usdt, entry_fee_usdt, est_exit_fee_usdt, est_slippage_usdt,
                est_funding_usdt, reserved_economic_risk_usdt, account_risk_budget_usdt,
                within_budget, updated_at_utc)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(position_id) DO UPDATE SET
                 gross_risk_usdt=excluded.gross_risk_usdt,
                 entry_fee_usdt=excluded.entry_fee_usdt,
                 est_exit_fee_usdt=excluded.est_exit_fee_usdt,
                 est_slippage_usdt=excluded.est_slippage_usdt,
                 est_funding_usdt=excluded.est_funding_usdt,
                 reserved_economic_risk_usdt=excluded.reserved_economic_risk_usdt,
                 within_budget=excluded.within_budget,
                 updated_at_utc=excluded.updated_at_utc""",
            (
                pos_id, acct_id, sym, direction, str(qty), float(entry_d), float(sl_d),
                float(round(gross_risk, 6)), float(round(entry_fee, 6)), float(round(est_exit_fee, 6)),
                float(round(est_slippage, 6)), float(round(est_funding, 6)),
                float(round(econ_risk, 6)), float(round(budget, 6)), within_budget, now_iso,
            ),
        )

        # Live floating P&L using executable exit side (bid for LONG, ask for SHORT)
        q = quotes.get(sym, {})
        mark_exit = q.get("bid") if direction.upper() == "LONG" else q.get("ask")
        floating = 0.0
        if mark_exit is not None:
            sign = 1.0 if direction.upper() == "LONG" else -1.0
            gross_float = sign * (float(mark_exit) - float(entry_d)) * float(qty)
            floating = gross_float - float(entry_fee)

        used_margin = float(notional_entry / spec["leverage"])
        a = acct_state[acct_id]
        a["floating"] += floating
        a["fees"] += float(entry_fee)
        a["used_margin"] += used_margin
        a["reserved_risk"] += float(econ_risk)
        a["open_cnt"] += 1

        accounting_rows.append({
            "position_id": pos_id,
            "campaign_id": camp_id,
            "account_id": acct_id,
            "gross_risk_usdt": float(round(gross_risk, 6)),
            "entry_fee_usdt": float(round(entry_fee, 6)),
            "est_exit_fee_usdt": float(round(est_exit_fee, 6)),
            "est_slippage_usdt": float(round(est_slippage, 6)),
            "est_funding_usdt": float(round(est_funding, 6)),
            "reserved_economic_risk_usdt": float(round(econ_risk, 6)),
            "account_risk_budget_usdt": float(round(budget, 6)),
            "within_budget": bool(within_budget),
            "mark_exit_price": mark_exit,
            "floating_pnl_usdt": round(floating, 6),
        })

    for acct_id, a in acct_state.items():
        equity = a["initial"] + a["realized"] + a["floating"]
        free_margin = max(0.0, equity - a["used_margin"])
        dd = max(0.0, a["initial"] - equity)
        conn.execute(
            """UPDATE shadow_virtual_accounts
               SET current_equity_usdt=?, floating_pnl_usdt=?, fees_paid_usdt=?,
                   used_margin_usdt=?, free_margin_usdt=?, reserved_risk_usdt=?,
                   max_drawdown_usdt=MAX(COALESCE(max_drawdown_usdt, 0.0), ?),
                   open_positions_count=?, pending_entries_count=?, closed_positions_count=?,
                   broker_pnl_delta=0.0, updated_at_utc=?
               WHERE account_id=?""",
            (
                round(equity, 6), round(a["floating"], 6), round(a["fees"], 6),
                round(a["used_margin"], 6), round(free_margin, 6), round(a["reserved_risk"], 6),
                round(dd, 6), a["open_cnt"], a["pending_cnt"], a["closed_cnt"], now_iso, acct_id,
            ),
        )
    conn.commit()
    return {"reconciled_positions": len(accounting_rows), "accounting": accounting_rows}


def _flush_parquet_batch(batch: list[dict[str, Any]], batch_idx: int, ts_tag: str) -> tuple[int, str | None]:
    if not batch:
        return 0, None
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    out_path = ARCHIVE_DIR / f"ws_stream_{ts_tag}_b{batch_idx:03d}.parquet"
    pq.write_table(pa.Table.from_pylist(batch), out_path, compression="zstd")
    return len(batch), str(out_path)


async def run_ws(duration_sec: int, execute_paper: bool = True) -> dict[str, Any]:
    stats: dict[str, Any] = {
        "raw_events": 0,
        "parsed_events": 0,
        "persisted_events": 0,
        "filtered_events": 0,
        "dropped_events": 0,
        "duplicate_events": 0,
        "sequence_gaps": 0,
        "book_ticker_events": 0,
        "trade_events": 0,
        "agg_trade_events": 0,
        "eth_best_bid": None,
        "eth_best_ask": None,
        "btc_best_bid": None,
        "btc_best_ask": None,
        "duration_sec": 0.0,
        "stream_source": "binance_usdm_ws_combined_bookTicker_trade_aggTrade",
    }
    batch: list[dict[str, Any]] = []
    files_written: list[str] = []
    batch_idx = 0
    seen_ids: set[tuple[str, str, int]] = set()
    last_trade_seq: dict[str, int] = {}
    ts_tag = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    t0 = time.monotonic()
    async with websockets.connect(WS_URL, ping_interval=20, open_timeout=10) as ws:
        while (time.monotonic() - t0) < duration_sec:
            remaining = max(0.2, duration_sec - (time.monotonic() - t0))
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=min(2.0, remaining))
            except asyncio.TimeoutError:
                continue
            rx_utc = datetime.now(UTC).isoformat()
            stats["raw_events"] += 1
            try:
                msg = json.loads(raw)
                data = msg.get("data", {})
                stream = msg.get("stream", "")
                evt = data.get("e", "")
                sym = data.get("s", "")
                stats["parsed_events"] += 1
            except Exception:
                stats["dropped_events"] += 1
                continue

            if stream.endswith("@bookTicker") or evt == "bookTicker":
                seq = int(data.get("u", 0))
                key = (sym, "bookTicker", seq)
                if key in seen_ids:
                    stats["duplicate_events"] += 1
                    continue
                seen_ids.add(key)
                stats["book_ticker_events"] += 1
                if sym == "ETHUSDT":
                    stats["eth_best_bid"] = float(data["b"])
                    stats["eth_best_ask"] = float(data["a"])
                elif sym == "BTCUSDT":
                    stats["btc_best_bid"] = float(data["b"])
                    stats["btc_best_ask"] = float(data["a"])
                batch.append({
                    "stream": stream, "symbol": sym, "event_type": "bookTicker",
                    "price": float(data["b"]), "ask_price": float(data["a"]),
                    "qty": float(data.get("B", 0.0)), "exchange_ts_ms": int(data.get("T", 0)),
                    "seq_id": seq, "receive_ts_utc": rx_utc,
                })
            elif stream.endswith("@trade") or evt == "trade":
                seq = int(data.get("t", 0))
                key = (sym, "trade", seq)
                if key in seen_ids:
                    stats["duplicate_events"] += 1
                    continue
                seen_ids.add(key)
                if sym in last_trade_seq and seq > last_trade_seq[sym] + 1:
                    stats["sequence_gaps"] += (seq - last_trade_seq[sym] - 1)
                last_trade_seq[sym] = max(last_trade_seq.get(sym, 0), seq)
                stats["trade_events"] += 1
                batch.append({
                    "stream": stream, "symbol": sym, "event_type": "trade",
                    "price": float(data["p"]), "ask_price": float(data["p"]),
                    "qty": float(data["q"]), "exchange_ts_ms": int(data.get("T", 0)),
                    "seq_id": seq, "receive_ts_utc": rx_utc,
                })
            elif stream.endswith("@aggTrade") or evt == "aggTrade":
                stats["agg_trade_events"] += 1
            else:
                stats["filtered_events"] += 1

            if len(batch) >= ARCHIVE_BATCH_SIZE:
                batch_idx += 1
                n, fpath = _flush_parquet_batch(batch, batch_idx, ts_tag)
                stats["persisted_events"] += n
                if fpath:
                    files_written.append(fpath)
                batch.clear()

    if batch:
        batch_idx += 1
        n, fpath = _flush_parquet_batch(batch, batch_idx, ts_tag)
        stats["persisted_events"] += n
        if fpath:
            files_written.append(fpath)
        batch.clear()

    stats["duration_sec"] = round(time.monotonic() - t0, 2)
    stats["archive_files"] = files_written

    eth_pi = _fetch_premium_index("ETHUSDT")
    btc_pi = _fetch_premium_index("BTCUSDT")
    stats["eth_mark_price"] = float(eth_pi["markPrice"]) if "markPrice" in eth_pi else None
    stats["eth_index_price"] = float(eth_pi["indexPrice"]) if "indexPrice" in eth_pi else None
    stats["eth_funding_rate"] = float(eth_pi["lastFundingRate"]) if "lastFundingRate" in eth_pi else None
    stats["btc_mark_price"] = float(btc_pi["markPrice"]) if "markPrice" in btc_pi else None

    conn = _connect_db()
    _ensure_tables(conn)
    conn.execute(
        """INSERT INTO shadow_ws_status
           (book_ticker_events, agg_trade_events, trade_events, raw_events,
            parsed_events, persisted_events, filtered_events, dropped_events,
            duplicate_events, sequence_gaps,
            eth_best_bid, eth_best_ask, btc_best_bid, btc_best_ask,
            eth_mark_price, eth_index_price, eth_funding_rate, btc_mark_price,
            stream_source, duration_sec, recorded_at_utc)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            stats["book_ticker_events"], stats["agg_trade_events"], stats["trade_events"],
            stats["raw_events"], stats["parsed_events"], stats["persisted_events"],
            stats["filtered_events"], stats["dropped_events"], stats["duplicate_events"],
            stats["sequence_gaps"],
            stats.get("eth_best_bid"), stats.get("eth_best_ask"),
            stats.get("btc_best_bid"), stats.get("btc_best_ask"),
            stats.get("eth_mark_price"), stats.get("eth_index_price"),
            stats.get("eth_funding_rate"), stats.get("btc_mark_price"),
            stats["stream_source"], stats["duration_sec"], datetime.now(UTC).isoformat(),
        ),
    )
    conn.commit()

    quotes = {
        "ETHUSDT": {"bid": stats["eth_best_bid"], "ask": stats["eth_best_ask"]},
        "BTCUSDT": {"bid": stats["btc_best_bid"], "ask": stats["btc_best_ask"]},
    }
    funding = {"ETHUSDT": stats["eth_funding_rate"], "BTCUSDT": 0.0}
    reconcile = reconcile_open_positions_and_accounts(conn, quotes, funding) if execute_paper else {"reconciled_positions": 0, "accounting": []}
    stats["account_reconciliation"] = reconcile

    _upsert_health(conn, "live_ws_monitor", "HEALTHY", "CONNECTED", {
        "raw_events": stats["raw_events"],
        "parsed_events": stats["parsed_events"],
        "persisted_events": stats["persisted_events"],
        "dropped_events": stats["dropped_events"],
        "duplicate_events": stats["duplicate_events"],
        "sequence_gaps": stats["sequence_gaps"],
        "book_ticker_events": stats["book_ticker_events"],
        "trade_events": stats["trade_events"],
        "agg_trade_events": stats["agg_trade_events"],
        "eth_best_bid": stats["eth_best_bid"],
        "eth_best_ask": stats["eth_best_ask"],
    })
    _upsert_health(conn, "paper_execution_monitor", "HEALTHY", "ACTIVE_VIRTUAL_ONLY", reconcile)
    _upsert_health(conn, "market_archive_writer", "HEALTHY", "ZSTD_PARQUET_BATCHED_OK", {
        "persisted_events": stats["persisted_events"],
        "batches": batch_idx,
        "files": files_written,
    })
    conn.close()
    return stats


async def run_ws_persistent(flush_sec: int = 15, max_runtime_sec: int = 0, execute_paper: bool = True) -> dict[str, Any]:
    """Maintain ONE uninterrupted Binance USD-M WebSocket connection indefinitely.

    Archive flushing, REST mark/funding refresh, health heartbeats and account reconciliation
    run on an internal timer (flush_sec) WITHOUT disconnecting the WebSocket stream.
    """
    t_proc_start = time.monotonic()
    reconnect_count = 0
    backoff = 2
    last_flush_res: dict[str, Any] = {}
    batch: list[dict[str, Any]] = []
    seen_ids: set[tuple[str, str, int]] = set()
    last_trade_seq: dict[str, int] = {}
    last_rx_mono: float | None = None
    max_gap_sec = 0.0
    stats: dict[str, Any] = {
        "raw_events": 0, "parsed_events": 0, "persisted_events": 0,
        "filtered_events": 0, "dropped_events": 0, "duplicate_events": 0,
        "sequence_gaps": 0, "book_ticker_events": 0, "trade_events": 0, "agg_trade_events": 0,
        "eth_best_bid": None, "eth_best_ask": None, "btc_best_bid": None, "btc_best_ask": None,
        "stream_source": "binance_usdm_ws_persistent_bookTicker_trade_aggTrade",
    }
    batch_idx = 0
    ts_tag = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    def _flush_and_reconcile(conn_uptime: float) -> dict[str, Any]:
        nonlocal batch_idx, max_gap_sec
        files_written: list[str] = []
        if batch:
            batch_idx += 1
            n, fpath = _flush_parquet_batch(batch, batch_idx, ts_tag)
            stats["persisted_events"] += n
            if fpath:
                files_written.append(fpath)
            batch.clear()
        if len(seen_ids) > 100000:
            seen_ids.clear()

        eth_pi = _fetch_premium_index("ETHUSDT")
        btc_pi = _fetch_premium_index("BTCUSDT")
        eth_mark = float(eth_pi["markPrice"]) if "markPrice" in eth_pi else None
        eth_idx = float(eth_pi["indexPrice"]) if "indexPrice" in eth_pi else None
        eth_fr = float(eth_pi["lastFundingRate"]) if "lastFundingRate" in eth_pi else None
        btc_mark = float(btc_pi["markPrice"]) if "markPrice" in btc_pi else None

        conn = _connect_db()
        _ensure_tables(conn)
        conn.execute(
            """INSERT INTO shadow_ws_status
               (book_ticker_events, agg_trade_events, trade_events, raw_events,
                parsed_events, persisted_events, filtered_events, dropped_events,
                duplicate_events, sequence_gaps,
                eth_best_bid, eth_best_ask, btc_best_bid, btc_best_ask,
                eth_mark_price, eth_index_price, eth_funding_rate, btc_mark_price,
                stream_source, duration_sec, recorded_at_utc)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                stats["book_ticker_events"], stats["agg_trade_events"], stats["trade_events"],
                stats["raw_events"], stats["parsed_events"], stats["persisted_events"],
                stats["filtered_events"], stats["dropped_events"], stats["duplicate_events"],
                stats["sequence_gaps"],
                stats["eth_best_bid"], stats["eth_best_ask"],
                stats["btc_best_bid"], stats["btc_best_ask"],
                eth_mark, eth_idx, eth_fr, btc_mark,
                stats["stream_source"], round(conn_uptime, 2), datetime.now(UTC).isoformat(),
            ),
        )
        conn.commit()
        quotes = {
            "ETHUSDT": {"bid": stats["eth_best_bid"], "ask": stats["eth_best_ask"]},
            "BTCUSDT": {"bid": stats["btc_best_bid"], "ask": stats["btc_best_ask"]},
        }
        reconcile = reconcile_open_positions_and_accounts(conn, quotes, {"ETHUSDT": eth_fr, "BTCUSDT": 0.0}) if execute_paper else {"reconciled_positions": 0, "accounting": []}
        _upsert_health(conn, "live_ws_monitor", "HEALTHY", "CONNECTED_PERSISTENT", {
            "connection_uptime_sec": round(conn_uptime, 2),
            "reconnect_count": reconnect_count,
            "max_gap_sec": round(max_gap_sec, 3),
            "raw_events": stats["raw_events"],
            "persisted_events": stats["persisted_events"],
            "trade_events": stats["trade_events"],
            "eth_best_bid": stats["eth_best_bid"],
            "eth_best_ask": stats["eth_best_ask"],
        }, restart_count=reconnect_count)
        _upsert_health(conn, "paper_execution_monitor", "HEALTHY", "ACTIVE_VIRTUAL_ONLY", reconcile)
        _upsert_health(conn, "market_archive_writer", "HEALTHY", "ZSTD_PARQUET_BATCHED_OK", {
            "persisted_events": stats["persisted_events"], "batches": batch_idx, "files": files_written,
        })
        conn.close()
        return {
            "connection_uptime_sec": round(conn_uptime, 2),
            "reconnect_count": reconnect_count,
            "max_gap_sec": round(max_gap_sec, 3),
            "raw_events": stats["raw_events"],
            "persisted_events": stats["persisted_events"],
            "trade_events": stats["trade_events"],
            "eth_bid": stats["eth_best_bid"],
        }

    while True:
        if max_runtime_sec > 0 and (time.monotonic() - t_proc_start) >= max_runtime_sec:
            break
        t_conn = time.monotonic()
        last_flush = t_conn
        try:
            async with websockets.connect(WS_URL, ping_interval=20, open_timeout=10) as ws:
                backoff = 2
                while True:
                    now_m = time.monotonic()
                    if max_runtime_sec > 0 and (now_m - t_proc_start) >= max_runtime_sec:
                        last_flush_res = _flush_and_reconcile(now_m - t_conn)
                        print(json.dumps(last_flush_res), flush=True)
                        return last_flush_res
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=2.0)
                    except asyncio.TimeoutError:
                        if (time.monotonic() - last_flush) >= flush_sec:
                            last_flush_res = _flush_and_reconcile(time.monotonic() - t_conn)
                            print(json.dumps(last_flush_res), flush=True)
                            last_flush = time.monotonic()
                        continue
                    rx_m = time.monotonic()
                    if last_rx_mono is not None:
                        max_gap_sec = max(max_gap_sec, rx_m - last_rx_mono)
                    last_rx_mono = rx_m
                    rx_utc = datetime.now(UTC).isoformat()
                    stats["raw_events"] += 1
                    try:
                        msg = json.loads(raw)
                        data = msg.get("data", {})
                        stream = msg.get("stream", "")
                        evt = data.get("e", "")
                        sym = data.get("s", "")
                        stats["parsed_events"] += 1
                    except Exception:
                        stats["dropped_events"] += 1
                        continue
                    if stream.endswith("@bookTicker") or evt == "bookTicker":
                        seq = int(data.get("u", 0))
                        key = (sym, "bookTicker", seq)
                        if key in seen_ids:
                            stats["duplicate_events"] += 1
                            continue
                        seen_ids.add(key)
                        stats["book_ticker_events"] += 1
                        if sym == "ETHUSDT":
                            stats["eth_best_bid"] = float(data["b"])
                            stats["eth_best_ask"] = float(data["a"])
                        elif sym == "BTCUSDT":
                            stats["btc_best_bid"] = float(data["b"])
                            stats["btc_best_ask"] = float(data["a"])
                        batch.append({
                            "stream": stream, "symbol": sym, "event_type": "bookTicker",
                            "price": float(data["b"]), "ask_price": float(data["a"]),
                            "qty": float(data.get("B", 0.0)), "exchange_ts_ms": int(data.get("T", 0)),
                            "seq_id": seq, "receive_ts_utc": rx_utc,
                        })
                    elif stream.endswith("@trade") or evt == "trade":
                        seq = int(data.get("t", 0))
                        key = (sym, "trade", seq)
                        if key in seen_ids:
                            stats["duplicate_events"] += 1
                            continue
                        seen_ids.add(key)
                        if sym in last_trade_seq and seq > last_trade_seq[sym] + 1:
                            stats["sequence_gaps"] += (seq - last_trade_seq[sym] - 1)
                        last_trade_seq[sym] = max(last_trade_seq.get(sym, 0), seq)
                        stats["trade_events"] += 1
                        batch.append({
                            "stream": stream, "symbol": sym, "event_type": "trade",
                            "price": float(data["p"]), "ask_price": float(data["p"]),
                            "qty": float(data["q"]), "exchange_ts_ms": int(data.get("T", 0)),
                            "seq_id": seq, "receive_ts_utc": rx_utc,
                        })
                    elif stream.endswith("@aggTrade") or evt == "aggTrade":
                        stats["agg_trade_events"] += 1
                    else:
                        stats["filtered_events"] += 1

                    if len(batch) >= ARCHIVE_BATCH_SIZE or (time.monotonic() - last_flush) >= flush_sec:
                        last_flush_res = _flush_and_reconcile(time.monotonic() - t_conn)
                        print(json.dumps(last_flush_res), flush=True)
                        last_flush = time.monotonic()
        except Exception as exc:
            reconnect_count += 1
            print(json.dumps({"ws_error": str(exc), "reconnect_count": reconnect_count, "retry_in_sec": backoff}), flush=True)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)
    return last_flush_res


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--duration-sec", type=int, default=8)
    p.add_argument("--continuous", action="store_true")
    p.add_argument("--max-runtime-sec", type=int, default=0, help="0 = run indefinitely in --continuous mode")
    p.add_argument("--cycle-sec", type=int, default=15, help="Archive flush & reconciliation interval (WS stays connected)")
    p.add_argument("--no-paper-exec", action="store_true")
    args = p.parse_args()
    if not args.continuous:
        res = asyncio.run(run_ws(args.duration_sec, execute_paper=not args.no_paper_exec))
        print(json.dumps(res, indent=2))
        return

    WS_PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    try:
        asyncio.run(run_ws_persistent(flush_sec=args.cycle_sec, max_runtime_sec=args.max_runtime_sec, execute_paper=not args.no_paper_exec))
    finally:
        WS_PID_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
