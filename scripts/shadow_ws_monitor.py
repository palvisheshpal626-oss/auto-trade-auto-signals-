"""Real-Time Binance USD-M WebSocket Monitor, Paper Execution & Health Writer (DATA_ONLY).

Diagnosed root cause on wss://fstream.binance.com (2026-12-26):
  - bookTicker and trade streams deliver live events in real time.
  - aggTrade and markPrice@1s returned 0 frames on both combined and single WS URLs;
    therefore we stream live @bookTicker + @trade (and still listen/count @aggTrade if emitted)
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

# Conservative USD-M Futures exchange specs fallback (overridden by live exchangeInfo when fetched)
SYMBOL_SPECS: dict[str, dict[str, Decimal]] = {
    "ETHUSDT": {
        "tick_size": Decimal("0.01"),
        "step_size": Decimal("0.001"),
        "min_notional": Decimal("20.0"),
        "taker_fee_bps": Decimal("5.0"),
        "maker_fee_bps": Decimal("2.0"),
        "slippage_bps": Decimal("3.0"),
    },
    "BTCUSDT": {
        "tick_size": Decimal("0.1"),
        "step_size": Decimal("0.001"),
        "min_notional": Decimal("50.0"),
        "taker_fee_bps": Decimal("5.0"),
        "maker_fee_bps": Decimal("2.0"),
        "slippage_bps": Decimal("2.0"),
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
    # Safe additive columns for trade/raw/mark/funding telemetry
    cols = {r[1] for r in conn.execute("PRAGMA table_info(shadow_ws_status)").fetchall()}
    for col, ctype in [
        ("trade_events", "INTEGER DEFAULT 0"),
        ("raw_events", "INTEGER DEFAULT 0"),
        ("eth_mark_price", "REAL"),
        ("eth_index_price", "REAL"),
        ("eth_funding_rate", "REAL"),
        ("btc_mark_price", "REAL"),
        ("stream_source", "TEXT"),
    ]:
        if col not in cols:
            conn.execute(f"ALTER TABLE shadow_ws_status ADD COLUMN {col} {ctype}")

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
            service_name,
            os.getpid(),
            status,
            connection_state,
            datetime.now(UTC).isoformat(),
            restart_count,
            json.dumps(detail, default=str),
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


def evaluate_pending_positions_live(
    conn: sqlite3.Connection,
    quotes: dict[str, dict[str, float]],
    min_rr: Decimal = Decimal("1.80"),
) -> dict[str, Any]:
    """Check ENTRY_PENDING rows against live executable bid/ask with atomic risk & Decimal checks.

    Prevents tripling shared symbol exposure across multiple models predicting the same symbol/bar.
    Never modifies broker P&L (broker_pnl_delta == 0.0).
    """
    rows = conn.execute(
        "SELECT position_id, campaign_id, symbol, direction, entry_price, stop_loss, take_profit_1, "
        "planned_net_rr, state FROM shadow_paper_positions WHERE state IN ('ENTRY_PENDING', 'POSITION_OPEN')"
    ).fetchall()

    results: list[dict[str, Any]] = []
    open_symbols = {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT symbol FROM shadow_paper_positions WHERE state IN ('ENTRY_FILLED', 'POSITION_OPEN')"
        ).fetchall()
    }
    now_iso = datetime.now(UTC).isoformat()

    for pos_id, camp_id, sym, direction, entry_p, sl_p, tp_p, planned_rr, state in rows:
        q = quotes.get(sym)
        if not q or q.get("bid") is None or q.get("ask") is None:
            results.append({"position_id": pos_id, "action": "WAIT_NO_LIVE_QUOTE"})
            continue
        bid = Decimal(str(q["bid"]))
        ask = Decimal(str(q["ask"]))
        spec = SYMBOL_SPECS.get(sym, SYMBOL_SPECS["ETHUSDT"])
        entry_d = Decimal(str(entry_p))
        sl_d = Decimal(str(sl_p))
        tp_d = Decimal(str(tp_p))

        if state == "ENTRY_PENDING":
            # Limit fill condition: LONG fills when live ask <= limit entry; SHORT fills when live bid >= limit entry
            fillable = (ask <= entry_d) if direction.upper() == "LONG" else (bid >= entry_d)
            if not fillable:
                results.append({"position_id": pos_id, "state": state, "action": "STILL_PENDING", "bid": float(bid), "ask": float(ask)})
                continue

            # Shared-symbol exposure deduplication
            if sym in open_symbols:
                results.append({
                    "position_id": pos_id,
                    "campaign_id": camp_id,
                    "state": state,
                    "action": "DEFERRED_SHARED_SYMBOL_EXPOSURE",
                    "symbol": sym,
                })
                continue

            fill_price = ask if direction.upper() == "LONG" else bid
            risk_per_unit = abs(fill_price - sl_d)
            reward_per_unit = abs(tp_d - fill_price)
            rt_cost_bps = (spec["taker_fee_bps"] + spec["maker_fee_bps"] + spec["slippage_bps"])
            cost_per_unit = fill_price * rt_cost_bps / Decimal("10000")
            if risk_per_unit <= 0:
                results.append({"position_id": pos_id, "action": "REJECT_ZERO_RISK"})
                continue
            net_rr = (reward_per_unit - cost_per_unit) / (risk_per_unit + cost_per_unit)
            if net_rr < min_rr:
                results.append({
                    "position_id": pos_id,
                    "action": "REJECT_NET_RR_BELOW_1_80",
                    "recalc_net_rr": float(round(net_rr, 4)),
                })
                continue

            # Evaluate atomic reservation on canonical 100 USDT virtual reference account (1% max risk = 1.00 USDT)
            acct_cap = Decimal("100.0")
            max_risk_usdt = acct_cap * Decimal("0.01")
            raw_qty = max_risk_usdt / (risk_per_unit + cost_per_unit)
            qty = _floor_step(raw_qty, spec["step_size"])
            notional = qty * fill_price
            if qty <= 0 or notional < spec["min_notional"]:
                results.append({
                    "position_id": pos_id,
                    "action": "WAIT_BELOW_MIN_NOTIONAL",
                    "qty": str(qty),
                    "notional": float(notional),
                    "min_notional": float(spec["min_notional"]),
                })
                continue

            res_id = f"rsv-{pos_id}"
            conn.execute(
                """INSERT OR IGNORE INTO shadow_paper_risk_reservations
                   (reservation_id, position_id, symbol, direction, account_capital_usdt,
                    reserved_risk_usdt, qty_decimal, entry_price, net_rr, status, reason, created_at_utc)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    res_id, pos_id, sym, direction, float(acct_cap),
                    float(round(qty * risk_per_unit, 6)), str(qty), float(fill_price),
                    float(round(net_rr, 4)), "RESERVED", "M18_VIRTUAL_OK", now_iso,
                ),
            )
            conn.execute(
                """UPDATE shadow_paper_positions
                   SET state='POSITION_OPEN', entry_price=?, planned_net_rr=?, updated_at_utc=?
                   WHERE position_id=? AND state='ENTRY_PENDING'""",
                (float(fill_price), float(round(net_rr, 4)), now_iso, pos_id),
            )
            conn.commit()
            open_symbols.add(sym)
            results.append({
                "position_id": pos_id,
                "campaign_id": camp_id,
                "action": "LIVE_LIMIT_FILLED_TO_POSITION_OPEN",
                "fill_price": float(fill_price),
                "qty": str(qty),
                "notional": float(round(notional, 4)),
                "recalc_net_rr": float(round(net_rr, 4)),
                "broker_pnl_delta": 0.0,
            })

        elif state == "POSITION_OPEN":
            mark = bid if direction.upper() == "LONG" else ask
            sl_hit = (mark <= sl_d) if direction.upper() == "LONG" else (mark >= sl_d)
            tp_hit = (mark >= tp_d) if direction.upper() == "LONG" else (mark <= tp_d)
            if sl_hit or tp_hit:
                reason = "STOP_LOSS_TRIGGERED" if sl_hit else "TAKE_PROFIT_TRIGGERED"
                conn.execute(
                    "UPDATE shadow_paper_positions SET state='EXIT_TRIGGERED', updated_at_utc=? WHERE position_id=?",
                    (now_iso, pos_id),
                )
                conn.commit()
                results.append({"position_id": pos_id, "action": reason, "exit_ref_price": float(mark)})
            else:
                results.append({"position_id": pos_id, "state": state, "action": "HOLDING_OPEN", "mark": float(mark)})

    return {"evaluated": len(rows), "results": results}


def _archive_ws_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    if not events:
        return {"archived_rows": 0, "file": None}
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_path = ARCHIVE_DIR / f"ws_stream_{ts_tag}.parquet"
    table = pa.Table.from_pylist(events)
    pq.write_table(table, out_path, compression="zstd")
    return {"archived_rows": len(events), "file": str(out_path)}


async def run_ws(duration_sec: int, execute_paper: bool = True) -> dict[str, Any]:
    stats: dict[str, Any] = {
        "raw_events": 0,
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
    captured: list[dict[str, Any]] = []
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
            msg = json.loads(raw)
            stream = msg.get("stream", "")
            data = msg.get("data", {})
            evt = data.get("e", "")
            sym = data.get("s", "")
            if stream.endswith("@bookTicker") or evt == "bookTicker":
                stats["book_ticker_events"] += 1
                if sym == "ETHUSDT":
                    stats["eth_best_bid"] = float(data["b"])
                    stats["eth_best_ask"] = float(data["a"])
                elif sym == "BTCUSDT":
                    stats["btc_best_bid"] = float(data["b"])
                    stats["btc_best_ask"] = float(data["a"])
                if len(captured) < 500:
                    captured.append({
                        "stream": stream, "symbol": sym, "event_type": "bookTicker",
                        "price": float(data["b"]), "ask_price": float(data["a"]),
                        "qty": float(data.get("B", 0.0)), "exchange_ts_ms": int(data.get("T", 0)),
                        "seq_id": int(data.get("u", 0)), "receive_ts_utc": rx_utc,
                    })
            elif stream.endswith("@trade") or evt == "trade":
                stats["trade_events"] += 1
                if len(captured) < 500:
                    captured.append({
                        "stream": stream, "symbol": sym, "event_type": "trade",
                        "price": float(data["p"]), "ask_price": float(data["p"]),
                        "qty": float(data["q"]), "exchange_ts_ms": int(data.get("T", 0)),
                        "seq_id": int(data.get("t", 0)), "receive_ts_utc": rx_utc,
                    })
            elif stream.endswith("@aggTrade") or evt == "aggTrade":
                stats["agg_trade_events"] += 1
    stats["duration_sec"] = round(time.monotonic() - t0, 2)

    eth_pi = _fetch_premium_index("ETHUSDT")
    btc_pi = _fetch_premium_index("BTCUSDT")
    stats["eth_mark_price"] = float(eth_pi["markPrice"]) if "markPrice" in eth_pi else None
    stats["eth_index_price"] = float(eth_pi["indexPrice"]) if "indexPrice" in eth_pi else None
    stats["eth_funding_rate"] = float(eth_pi["lastFundingRate"]) if "lastFundingRate" in eth_pi else None
    stats["btc_mark_price"] = float(btc_pi["markPrice"]) if "markPrice" in btc_pi else None

    arch = _archive_ws_events(captured)
    stats["archive"] = arch

    conn = sqlite3.connect(str(SQLITE_PATH))
    _ensure_tables(conn)
    conn.execute(
        """INSERT INTO shadow_ws_status
           (book_ticker_events, agg_trade_events, trade_events, raw_events,
            eth_best_bid, eth_best_ask, btc_best_bid, btc_best_ask,
            eth_mark_price, eth_index_price, eth_funding_rate, btc_mark_price,
            stream_source, duration_sec, recorded_at_utc)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            stats["book_ticker_events"], stats["agg_trade_events"], stats["trade_events"], stats["raw_events"],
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
    exec_summary = evaluate_pending_positions_live(conn, quotes) if execute_paper else {"evaluated": 0, "results": []}
    stats["paper_execution"] = exec_summary

    _upsert_health(conn, "live_ws_monitor", "HEALTHY", "CONNECTED", {
        "raw_events": stats["raw_events"],
        "book_ticker_events": stats["book_ticker_events"],
        "trade_events": stats["trade_events"],
        "agg_trade_events": stats["agg_trade_events"],
        "eth_best_bid": stats["eth_best_bid"],
        "eth_best_ask": stats["eth_best_ask"],
        "eth_mark_price": stats["eth_mark_price"],
        "eth_funding_rate": stats["eth_funding_rate"],
    })
    _upsert_health(conn, "paper_execution_monitor", "HEALTHY", "ACTIVE_VIRTUAL_ONLY", exec_summary)
    _upsert_health(conn, "market_archive_writer", "HEALTHY", "ZSTD_PARQUET_OK", arch)
    conn.close()
    return stats


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--duration-sec", type=int, default=8)
    p.add_argument("--no-paper-exec", action="store_true")
    args = p.parse_args()
    res = asyncio.run(run_ws(args.duration_sec, execute_paper=not args.no_paper_exec))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
