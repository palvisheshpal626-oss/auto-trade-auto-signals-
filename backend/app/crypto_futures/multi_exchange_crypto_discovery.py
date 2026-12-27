"""Multi-Exchange Public Crypto Instrument Discovery (read-only, zero private keys, zero geo-bypass).

Distinguishes:
- venue_instrument_count: tradable contracts across exchanges (e.g. BTCUSDT@BINANCE + BTCUSDT@BYBIT = 2)
- unique_base_asset_count: distinct cryptocurrencies (e.g. BTC = 1)
Never invents instruments and gracefully records unreachable/restricted exchanges.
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

DISCOVERY_VERSION = "multi-exch-discovery-v1.0.0"
HTTP_TIMEOUT = 20.0


def _get_json(url: str, *, method: str = "GET", body: dict[str, Any] | None = None) -> Any:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"User-Agent": "AI-Trading-Terminal/1.0 (public-readonly)"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _fetch_binance_usdm() -> list[dict[str, Any]]:
    d = _get_json("https://fapi.binance.com/fapi/v1/exchangeInfo")
    out = []
    for s in d.get("symbols") or []:
        if s.get("status") == "TRADING":
            out.append({
                "exchange": "BINANCE",
                "market_type": str(s.get("contractType") or "PERPETUAL"),
                "symbol": str(s["symbol"]).upper(),
                "base_asset": str(s.get("baseAsset") or "").upper(),
                "quote_asset": str(s.get("quoteAsset") or "").upper(),
            })
    return out


def _fetch_binance_spot() -> list[dict[str, Any]]:
    d = _get_json("https://api.binance.com/api/v3/exchangeInfo")
    out = []
    for s in d.get("symbols") or []:
        if s.get("status") == "TRADING" and s.get("isSpotTradingAllowed", True):
            out.append({
                "exchange": "BINANCE",
                "market_type": "SPOT",
                "symbol": str(s["symbol"]).upper(),
                "base_asset": str(s.get("baseAsset") or "").upper(),
                "quote_asset": str(s.get("quoteAsset") or "").upper(),
            })
    return out


def _fetch_bybit_linear() -> list[dict[str, Any]]:
    from urllib.parse import quote
    url = "https://api.bybit.com/v5/market/instruments-info?category=linear&limit=1000"
    cursor = ""
    seen = set()
    items = []
    while True:
        page = _get_json(url + ("&cursor=" + quote(cursor, safe="") if cursor else ""))
        if page.get("retCode", 0) != 0:
            raise ValueError("Bybit instruments unavailable")
        items.extend(page["result"]["list"])
        cursor = page["result"].get("nextPageCursor")
        if not cursor:
            break
        if cursor in seen:
            raise ValueError("Repeated Bybit cursor")
        seen.add(cursor)
    out = []
    for s in items:
        if s.get("status") == "Trading":
            out.append({
                "exchange": "BYBIT",
                "market_type": str(s.get("contractType") or "LINEAR_PERPETUAL").upper(),
                "symbol": str(s["symbol"]).upper(),
                "base_asset": str(s.get("baseCoin") or "").upper(),
                "quote_asset": str(s.get("quoteCoin") or "").upper(),
            })
    return out


def _fetch_okx_swap() -> list[dict[str, Any]]:
    d = _get_json("https://www.okx.com/api/v5/public/instruments?instType=SWAP")
    out = []
    for s in d.get("data") or []:
        if s.get("state") == "live":
            inst = str(s.get("instId") or "").upper()
            parts = inst.split("-")
            out.append({
                "exchange": "OKX",
                "market_type": "PERPETUAL",
                "symbol": inst,
                "base_asset": parts[0] if parts else inst,
                "quote_asset": parts[1] if len(parts) > 1 else "USDT",
            })
    return out


def _fetch_bitget_usdt() -> list[dict[str, Any]]:
    d = _get_json("https://api.bitget.com/api/v2/mix/market/contracts?productType=USDT-FUTURES")
    out = []
    for s in d.get("data") or []:
        if s.get("symbolStatus") == "normal":
            out.append({
                "exchange": "BITGET",
                "market_type": "PERPETUAL",
                "symbol": str(s["symbol"]).upper(),
                "base_asset": str(s.get("baseCoin") or "").upper(),
                "quote_asset": str(s.get("quoteCoin") or "").upper(),
            })
    return out


def _fetch_gate_usdt() -> list[dict[str, Any]]:
    d = _get_json("https://api.gateio.ws/api/v4/futures/usdt/contracts")
    out = []
    for s in d or []:
        if not s.get("in_delisting", False):
            name = str(s.get("name") or "").upper()
            parts = name.split("_")
            out.append({
                "exchange": "GATEIO",
                "market_type": "PERPETUAL",
                "symbol": name,
                "base_asset": parts[0] if parts else name,
                "quote_asset": parts[1] if len(parts) > 1 else "USDT",
            })
    return out


def _fetch_kucoin_futures() -> list[dict[str, Any]]:
    d = _get_json("https://api-futures.kucoin.com/api/v1/contracts/active")
    out = []
    for s in d.get("data") or []:
        if s.get("status") == "Open":
            out.append({
                "exchange": "KUCOIN",
                "market_type": "PERPETUAL" if s.get("isInverse") is False else "INVERSE",
                "symbol": str(s.get("symbol") or "").upper(),
                "base_asset": str(s.get("baseCurrency") or "").upper(),
                "quote_asset": str(s.get("quoteCurrency") or "").upper(),
            })
    return out


def _fetch_hyperliquid() -> list[dict[str, Any]]:
    d = _get_json("https://api.hyperliquid.xyz/info", method="POST", body={"type": "meta"})
    out = []
    for s in d.get("universe") or []:
        if not s.get("isDelisted", False):
            name = str(s.get("name") or "").upper()
            out.append({
                "exchange": "HYPERLIQUID",
                "market_type": "PERPETUAL",
                "symbol": f"{name}-USD",
                "base_asset": name,
                "quote_asset": "USD",
            })
    return out


def _fetch_mexc_futures() -> list[dict[str, Any]]:
    d = _get_json("https://contract.mexc.com/api/v1/contract/detail")
    out = []
    for s in d.get("data") or []:
        if s.get("state") == 0:
            out.append({
                "exchange": "MEXC",
                "market_type": "PERPETUAL",
                "symbol": str(s.get("symbol") or "").upper(),
                "base_asset": str(s.get("baseCoin") or "").upper(),
                "quote_asset": str(s.get("quoteCoin") or "").upper(),
            })
    return out


_ADAPTERS = [
    ("BINANCE_USDM", _fetch_binance_usdm),
    ("BINANCE_SPOT", _fetch_binance_spot),
    ("BYBIT_LINEAR", _fetch_bybit_linear),
    ("OKX_SWAP", _fetch_okx_swap),
    ("BITGET_USDT", _fetch_bitget_usdt),
    ("GATEIO_USDT", _fetch_gate_usdt),
    ("KUCOIN_FUTURES", _fetch_kucoin_futures),
    ("HYPERLIQUID_PERP", _fetch_hyperliquid),
    ("MEXC_FUTURES", _fetch_mexc_futures),
]


def _persist_instruments(all_items: list[dict[str, Any]], db_path: Path | str | None = None) -> None:
    now = datetime.now(UTC).isoformat()
    conn = sqlite3.connect(str(db_path or DB_PATH), timeout=10.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS cf_multi_exchange_instruments (
                venue_key TEXT PRIMARY KEY,
                exchange TEXT NOT NULL,
                market_type TEXT NOT NULL,
                symbol TEXT NOT NULL,
                base_asset TEXT NOT NULL,
                quote_asset TEXT NOT NULL,
                updated_at_utc TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_mxi_base ON cf_multi_exchange_instruments(base_asset);
            """
        )
        rows = [
            (
                f"{it['exchange']}:{it['market_type']}:{it['symbol']}",
                it["exchange"], it["market_type"], it["symbol"],
                it["base_asset"], it["quote_asset"], now,
            )
            for it in all_items
        ]
        conn.executemany(
            "INSERT INTO cf_multi_exchange_instruments "
            "(venue_key, exchange, market_type, symbol, base_asset, quote_asset, updated_at_utc) "
            "VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(venue_key) DO UPDATE SET updated_at_utc=excluded.updated_at_utc",
            rows,
        )
        conn.commit()
    finally:
        conn.close()


def discover_multi_exchange_crypto(*, persist: bool = True, db_path: Path | str | None = None) -> dict[str, Any]:
    """Concurrently discover genuine public crypto instruments across accessible exchanges."""
    t0 = time.perf_counter()
    per_adapter: list[dict[str, Any]] = []
    all_items: list[dict[str, Any]] = []
    unique_keys: set[str] = set()
    unique_bases: set[str] = set()

    with ThreadPoolExecutor(max_workers=len(_ADAPTERS)) as ex:
        futs = {}
        for name, fn in _ADAPTERS:
            futs[ex.submit(fn)] = (name, time.perf_counter())
        for fut in as_completed(futs):
            name, st = futs[fut]
            ms = round((time.perf_counter() - st) * 1000.0, 1)
            try:
                items = fut.result()
                if not items:
                    raise ValueError("Empty discovery response")
                added = 0
                for it in items:
                    vk = f"{it['exchange']}:{it['market_type']}:{it['symbol']}"
                    if vk not in unique_keys:
                        unique_keys.add(vk)
                        all_items.append(it)
                        added += 1
                    if it.get("base_asset"):
                        unique_bases.add(it["base_asset"])
                per_adapter.append({"adapter": name, "status": "OK", "instruments": added, "elapsed_ms": ms})
            except Exception as exc:
                per_adapter.append({"adapter": name, "status": "UNAVAILABLE", "instruments": 0, "elapsed_ms": ms, "error": str(exc)[:140]})

    if persist and all_items:
        _persist_instruments(all_items, db_path=db_path)

    per_adapter.sort(key=lambda r: r["instruments"], reverse=True)
    ok_adapters = sum(1 for r in per_adapter if r["status"] == "OK")
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "discovery_version": DISCOVERY_VERSION,
        "adapters_attempted": len(_ADAPTERS),
        "adapters_connected": ok_adapters,
        "total_venue_instruments": len(all_items),
        "unique_cryptocurrencies": len(unique_bases),
        "elapsed_ms": elapsed_ms,
        "per_exchange": per_adapter,
        "persisted": bool(persist and all_items),
        "moti_summary": (
            f"Hi Vishesh! Discovered {len(all_items):,} tradable crypto instruments across {ok_adapters}/{len(_ADAPTERS)} "
            f"exchanges ({len(unique_bases):,} unique cryptocurrencies)."
        ),
        "safety_lock": dict(SAFETY_LOCK),
    }
