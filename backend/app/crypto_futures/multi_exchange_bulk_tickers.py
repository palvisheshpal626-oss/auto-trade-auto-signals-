"""Multi-Exchange Bulk Public Ticker Adapter (read-only, zero private keys, strict venue isolation).

Fetches LIVE bid, ask, last/mark price, 24h quote volume, and funding rate using ONE official
bulk public endpoint per exchange — NEVER substitutes one exchange's price for another.
Persists to SQLite `cf_multi_exchange_tickers` keyed by canonical `EXCHANGE:SYMBOL`.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
import time
from typing import Any
import urllib.request

from app.core.universal_intelligence_engine import DB_PATH, SAFETY_LOCK

TICKER_ADAPTER_VERSION = "multi-exch-bulk-tickers-v1.0.0"
HTTP_TIMEOUT = 20.0


def _get_json(url: str, *, method: str = "GET", body: dict[str, Any] | None = None) -> Any:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"User-Agent": "AI-Trading-Terminal/1.0 (public-readonly)"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _to_float(val: Any) -> float | None:
    try:
        if val is None or val == "":
            return None
        f = float(val)
        return f if f == f else None
    except Exception:
        return None


def _fetch_bybit_tickers() -> list[dict[str, Any]]:
    d = _get_json("https://api.bybit.com/v5/market/tickers?category=linear")
    out = []
    for r in (d.get("result") or {}).get("list") or []:
        bid, ask = _to_float(r.get("bid1Price")), _to_float(r.get("ask1Price"))
        last = _to_float(r.get("lastPrice")) or _to_float(r.get("markPrice"))
        mark = _to_float(r.get("markPrice")) or last
        fr = _to_float(r.get("fundingRate"))
        out.append({
            "exchange": "BYBIT",
            "symbol": str(r["symbol"]).upper(),
            "bid": bid, "ask": ask, "last_price": last, "mark_price": mark,
            "volume_24h_usd": _to_float(r.get("turnover24h")),
            "funding_rate_bps": (fr * 10000.0) if fr is not None else None,
        })
    return out


def _fetch_bitget_tickers() -> list[dict[str, Any]]:
    d = _get_json("https://api.bitget.com/api/v2/mix/market/tickers?productType=USDT-FUTURES")
    out = []
    for r in d.get("data") or []:
        bid, ask = _to_float(r.get("bidPr")), _to_float(r.get("askPr"))
        last = _to_float(r.get("lastPr"))
        mark = _to_float(r.get("markPrice")) or last
        fr = _to_float(r.get("fundingRate"))
        out.append({
            "exchange": "BITGET",
            "symbol": str(r["symbol"]).upper(),
            "bid": bid, "ask": ask, "last_price": last, "mark_price": mark,
            "volume_24h_usd": _to_float(r.get("usdtVolume")) or _to_float(r.get("quoteVolume")),
            "funding_rate_bps": (fr * 10000.0) if fr is not None else None,
        })
    return out


def _fetch_kucoin_tickers() -> list[dict[str, Any]]:
    d = _get_json("https://api-futures.kucoin.com/api/v1/allTickers")
    out = []
    for r in d.get("data") or []:
        bid, ask = _to_float(r.get("bestBidPrice")), _to_float(r.get("bestAskPrice"))
        last = _to_float(r.get("price"))
        out.append({
            "exchange": "KUCOIN",
            "symbol": str(r["symbol"]).upper(),
            "bid": bid, "ask": ask, "last_price": last, "mark_price": last,
            "volume_24h_usd": None,
            "funding_rate_bps": None,
        })
    return out


def _fetch_gate_tickers() -> list[dict[str, Any]]:
    d = _get_json("https://api.gateio.ws/api/v4/futures/usdt/tickers")
    out = []
    for r in d or []:
        bid, ask = _to_float(r.get("highest_bid")), _to_float(r.get("lowest_ask"))
        last = _to_float(r.get("last"))
        mark = _to_float(r.get("mark_price")) or last
        fr = _to_float(r.get("funding_rate"))
        out.append({
            "exchange": "GATEIO",
            "symbol": str(r["contract"]).upper(),
            "bid": bid, "ask": ask, "last_price": last, "mark_price": mark,
            "volume_24h_usd": _to_float(r.get("volume_24h_quote")),
            "funding_rate_bps": (fr * 10000.0) if fr is not None else None,
        })
    return out


def _fetch_mexc_tickers() -> list[dict[str, Any]]:
    d = _get_json("https://contract.mexc.com/api/v1/contract/ticker")
    out = []
    for r in d.get("data") or []:
        bid, ask = _to_float(r.get("bid1")), _to_float(r.get("ask1"))
        last = _to_float(r.get("lastPrice"))
        mark = _to_float(r.get("fairPrice")) or last
        fr = _to_float(r.get("fundingRate"))
        out.append({
            "exchange": "MEXC",
            "symbol": str(r["symbol"]).upper(),
            "bid": bid, "ask": ask, "last_price": last, "mark_price": mark,
            "volume_24h_usd": _to_float(r.get("amount24")),
            "funding_rate_bps": (fr * 10000.0) if fr is not None else None,
        })
    return out


def _fetch_hyperliquid_tickers() -> list[dict[str, Any]]:
    d = _get_json("https://api.hyperliquid.xyz/info", method="POST", body={"type": "metaAndAssetCtxs"})
    meta = (d[0].get("universe") if isinstance(d, list) and len(d) >= 2 else []) or []
    ctxs = (d[1] if isinstance(d, list) and len(d) >= 2 else []) or []
    out = []
    for u, ctx in zip(meta, ctxs):
        name = str(u.get("name") or "").upper()
        mark = _to_float(ctx.get("markPx"))
        fr = _to_float(ctx.get("funding"))
        out.append({
            "exchange": "HYPERLIQUID",
            "symbol": f"{name}-USD",
            "bid": mark, "ask": mark, "last_price": mark, "mark_price": mark,
            "volume_24h_usd": _to_float(ctx.get("dayNtlVlm")),
            "funding_rate_bps": (fr * 10000.0) if fr is not None else None,
        })
    return out


def _fetch_binance_usdm_tickers() -> list[dict[str, Any]]:
    d = _get_json("https://fapi.binance.com/fapi/v1/ticker/24hr")
    out = []
    for r in d or []:
        last = _to_float(r.get("lastPrice"))
        out.append({
            "exchange": "BINANCE",
            "symbol": str(r["symbol"]).upper(),
            "bid": None, "ask": None, "last_price": last, "mark_price": last,
            "volume_24h_usd": _to_float(r.get("quoteVolume")),
            "funding_rate_bps": None,
        })
    return out


_TICKER_ADAPTERS = [
    ("BINANCE_USDM", _fetch_binance_usdm_tickers),
    ("BYBIT_LINEAR", _fetch_bybit_tickers),
    ("BITGET_USDT", _fetch_bitget_tickers),
    ("KUCOIN_FUTURES", _fetch_kucoin_tickers),
    ("GATEIO_USDT", _fetch_gate_tickers),
    ("MEXC_FUTURES", _fetch_mexc_tickers),
    ("HYPERLIQUID_PERP", _fetch_hyperliquid_tickers),
]


def _persist_tickers(rows: list[dict[str, Any]], db_path: Path | str | None = None) -> None:
    now = datetime.now(UTC).isoformat()
    conn = sqlite3.connect(str(db_path or DB_PATH), timeout=10.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS cf_multi_exchange_tickers (
                ticker_key TEXT PRIMARY KEY,
                exchange TEXT NOT NULL,
                symbol TEXT NOT NULL,
                bid REAL,
                ask REAL,
                last_price REAL,
                mark_price REAL,
                spread_bps REAL,
                volume_24h_usd REAL,
                funding_rate_bps REAL,
                updated_at_utc TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_mxt_ex ON cf_multi_exchange_tickers(exchange);
            """
        )
        payload = []
        for r in rows:
            bid, ask, mark = r.get("bid"), r.get("ask"), r.get("mark_price")
            spread_bps = None
            if bid and ask and bid > 0 and ask >= bid:
                mid = (bid + ask) / 2.0
                spread_bps = round(((ask - bid) / mid) * 10000.0, 3) if mid > 0 else None
            payload.append((
                f"{r['exchange']}:{r['symbol']}",
                r["exchange"], r["symbol"], bid, ask, r.get("last_price"), mark,
                spread_bps, r.get("volume_24h_usd"), r.get("funding_rate_bps"), now,
            ))
        conn.executemany(
            "INSERT INTO cf_multi_exchange_tickers "
            "(ticker_key, exchange, symbol, bid, ask, last_price, mark_price, spread_bps, volume_24h_usd, funding_rate_bps, updated_at_utc) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(ticker_key) DO UPDATE SET bid=excluded.bid, ask=excluded.ask, last_price=excluded.last_price, "
            "mark_price=excluded.mark_price, spread_bps=excluded.spread_bps, volume_24h_usd=excluded.volume_24h_usd, "
            "funding_rate_bps=excluded.funding_rate_bps, updated_at_utc=excluded.updated_at_utc",
            payload,
        )
        conn.commit()
    finally:
        conn.close()


def sweep_multi_exchange_bulk_tickers(*, persist: bool = True, db_path: Path | str | None = None) -> dict[str, Any]:
    """Fetch LIVE bulk tickers from all 7 futures exchanges concurrently (1 bulk HTTP call each)."""
    t0 = time.perf_counter()
    all_rows: list[dict[str, Any]] = []
    per_exchange: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=len(_TICKER_ADAPTERS)) as ex:
        futs = {ex.submit(fn): (name, time.perf_counter()) for name, fn in _TICKER_ADAPTERS}
        for fut in as_completed(futs):
            name, st = futs[fut]
            ms = round((time.perf_counter() - st) * 1000.0, 1)
            try:
                items = fut.result()
                all_rows.extend(items)
                per_exchange.append({"adapter": name, "status": "OK", "tickers": len(items), "elapsed_ms": ms})
            except Exception as exc:
                per_exchange.append({"adapter": name, "status": "UNAVAILABLE", "tickers": 0, "elapsed_ms": ms, "error": str(exc)[:140]})

    if persist and all_rows:
        _persist_tickers(all_rows, db_path=db_path)

    per_exchange.sort(key=lambda x: x["tickers"], reverse=True)
    ok_cnt = sum(1 for x in per_exchange if x["status"] == "OK")
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "adapter_version": TICKER_ADAPTER_VERSION,
        "exchanges_attempted": len(_TICKER_ADAPTERS),
        "exchanges_ok": ok_cnt,
        "total_live_tickers": len(all_rows),
        "elapsed_ms": elapsed_ms,
        "tickers_per_sec": round(len(all_rows) / max(0.001, elapsed_ms / 1000.0), 1),
        "per_exchange": per_exchange,
        "persisted": bool(persist and all_rows),
        "moti_summary": (
            f"Hi Vishesh! Pulled {len(all_rows):,} live venue-specific futures tickers across "
            f"{ok_cnt}/{len(_TICKER_ADAPTERS)} exchanges in {elapsed_ms/1000.0:.2f} seconds."
        ),
        "safety_lock": dict(SAFETY_LOCK),
    }
