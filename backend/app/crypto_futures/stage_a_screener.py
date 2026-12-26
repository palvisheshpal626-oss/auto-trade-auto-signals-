"""Stage A High-Speed Full-Universe Binance USD-M USDT Perpetual Screener.

Uses exactly 3 exchange-wide public REST calls per sweep (~1-2 seconds for ALL 500+ symbols):
1. GET /fapi/v1/ticker/24hr      (lastPrice, quoteVolume, priceChangePercent, count)
2. GET /fapi/v1/ticker/bookTicker (bidPrice, askPrice, time)
3. GET /fapi/v1/premiumIndex      (markPrice, indexPrice, lastFundingRate, time)

Maintains SEPARATE timestamps for:
- exchange_quote_ts_ms (from exchange payload)
- recv_ts_ms (local UTC receipt)
Never modifies or fabricates Stage B technical-analysis timestamps.
DATA_ONLY: zero credentials, zero orders, zero broker mutations.
"""
from __future__ import annotations

import json
import sqlite3
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BINANCE_FAPI_BASE = "https://fapi.binance.com"
DEFAULT_SQLITE_PATH = Path(r"E:\AI tool for tr\data\sqlite\trading_system.db")


def _fetch_json(path: str, timeout: float = 10.0) -> Any:
    req = urllib.request.Request(
        f"{BINANCE_FAPI_BASE}{path}",
        headers={"User-Agent": "AITradingTerminal-StageAScreener/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def ensure_stage_a_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cf_stage_a_quotes (
            symbol TEXT PRIMARY KEY,
            bid REAL,
            ask REAL,
            last_price REAL,
            mark_price REAL,
            index_price REAL,
            spread_bps REAL,
            quote_volume_24h REAL,
            price_change_pct_24h REAL,
            trade_count_24h INTEGER,
            funding_rate_bps REAL,
            basis_bps REAL,
            exchange_quote_ts_ms INTEGER,
            recv_ts_ms INTEGER,
            updated_at_utc TEXT
        )
        """
    )
    conn.commit()


def run_stage_a_sweep(
    *,
    sqlite_path: Path = DEFAULT_SQLITE_PATH,
    persist: bool = True,
    timeout: float = 12.0,
) -> dict[str, Any]:
    """Screen 100% of Binance USD-M USDT perpetuals via 3 batch endpoints."""
    t0 = time.perf_counter()
    tickers_24h = _fetch_json("/fapi/v1/ticker/24hr", timeout=timeout)
    book_tickers = _fetch_json("/fapi/v1/ticker/bookTicker", timeout=timeout)
    premiums = _fetch_json("/fapi/v1/premiumIndex", timeout=timeout)
    recv_ts_ms = int(time.time() * 1000)
    now_iso = datetime.now(UTC).isoformat()

    book_map = {str(x["symbol"]): x for x in book_tickers if str(x.get("symbol", "")).endswith("USDT")}
    prem_map = {str(x["symbol"]): x for x in premiums if str(x.get("symbol", "")).endswith("USDT")}

    rows_out: list[tuple] = []
    liquid_ge_10m = 0
    fresh_quotes = 0
    missing_book = 0
    for tk in tickers_24h:
        sym = str(tk.get("symbol") or "")
        if not sym.endswith("USDT") or "_" in sym:
            continue
        bk = book_map.get(sym)
        pr = prem_map.get(sym)
        if not bk:
            missing_book += 1
            continue
        bid = float(bk.get("bidPrice") or 0.0)
        ask = float(bk.get("askPrice") or 0.0)
        last_px = float(tk.get("lastPrice") or 0.0)
        mark_px = float(pr.get("markPrice") or 0.0) if pr else 0.0
        index_px = float(pr.get("indexPrice") or 0.0) if pr else 0.0
        if bid <= 0 or ask <= 0 or ask < bid:
            missing_book += 1
            continue
        mid = 0.5 * (bid + ask)
        spread_bps = ((ask - bid) / mid) * 10000.0 if mid > 0 else None
        qv = float(tk.get("quoteVolume") or 0.0)
        chg = float(tk.get("priceChangePercent") or 0.0)
        cnt = int(tk.get("count") or 0)
        funding_bps = float(pr.get("lastFundingRate") or 0.0) * 10000.0 if pr else None
        basis_bps = ((mark_px - index_px) / index_px) * 10000.0 if (mark_px > 0 and index_px > 0) else None
        ex_ts = int(bk.get("time") or (pr.get("time") if pr else 0) or recv_ts_ms)
        if qv >= 10_000_000.0:
            liquid_ge_10m += 1
        if abs(recv_ts_ms - ex_ts) <= 60_000:
            fresh_quotes += 1
        rows_out.append((
            sym, bid, ask, last_px, mark_px, index_px,
            round(spread_bps, 4) if spread_bps is not None else None,
            qv, chg, cnt,
            round(funding_bps, 4) if funding_bps is not None else None,
            round(basis_bps, 4) if basis_bps is not None else None,
            ex_ts, recv_ts_ms, now_iso,
        ))

    if persist and rows_out:
        conn = sqlite3.connect(str(sqlite_path), timeout=10.0)
        try:
            conn.execute("PRAGMA busy_timeout=10000")
            ensure_stage_a_schema(conn)
            conn.executemany(
                """
                INSERT INTO cf_stage_a_quotes (
                    symbol, bid, ask, last_price, mark_price, index_price,
                    spread_bps, quote_volume_24h, price_change_pct_24h, trade_count_24h,
                    funding_rate_bps, basis_bps, exchange_quote_ts_ms, recv_ts_ms, updated_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    bid=excluded.bid, ask=excluded.ask, last_price=excluded.last_price,
                    mark_price=excluded.mark_price, index_price=excluded.index_price,
                    spread_bps=excluded.spread_bps, quote_volume_24h=excluded.quote_volume_24h,
                    price_change_pct_24h=excluded.price_change_pct_24h, trade_count_24h=excluded.trade_count_24h,
                    funding_rate_bps=excluded.funding_rate_bps, basis_bps=excluded.basis_bps,
                    exchange_quote_ts_ms=excluded.exchange_quote_ts_ms, recv_ts_ms=excluded.recv_ts_ms,
                    updated_at_utc=excluded.updated_at_utc
                """,
                rows_out,
            )
            conn.commit()
        finally:
            conn.close()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "ok": len(rows_out) > 0,
        "http_calls_used": 3,
        "elapsed_ms": elapsed_ms,
        "symbols_per_sec": round(len(rows_out) / max(elapsed_ms / 1000.0, 0.001), 1),
        "screened_count": len(rows_out),
        "fresh_quote_count_60s": fresh_quotes,
        "liquid_ge_10m_count": liquid_ge_10m,
        "missing_book_count": missing_book,
        "persisted": bool(persist and rows_out),
        "updated_at_utc": now_iso,
        "note": "Stage A updates quote freshness only; Stage B technical analysis timestamps are never altered.",
    }
