"""Multi-Exchange Public OHLCV Candle Adapter + Causal Stage B Technical Feature Runner.

Supports all 6 non-Binance futures exchanges with STRICT venue isolation:
- BYBIT_LINEAR, BITGET_USDT, KUCOIN_FUTURES, GATEIO_USDT, MEXC_FUTURES, HYPERLIQUID_PERP
Never substitutes Binance candles for another exchange (`execution_allowed=False`).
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

import numpy as np

from app.core.universal_intelligence_engine import DB_PATH, SAFETY_LOCK

OHLCV_ADAPTER_VERSION = "multi-exch-ohlcv-v1.0.0"
HTTP_TIMEOUT = 15.0


def _http_json(url: str, *, method: str = "GET", body: dict[str, Any] | None = None) -> Any:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"User-Agent": "AI-Trading-Terminal/1.0 (public-readonly)"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_venue_h1_candles(exchange: str, symbol: str, limit: int = 120) -> list[dict[str, float]]:
    """Fetch normalized ascending closed H1 OHLCV candles from the exchange's OWN public API."""
    ex = exchange.upper()
    sym = symbol.upper()
    rows: list[dict[str, float]] = []

    if ex == "BINANCE":
        from urllib.parse import urlencode
        query = urlencode(dict(symbol=sym, interval="1h", limit=min(limit, 1500)))
        for r in _http_json("https://fapi.binance.com/fapi/v1/klines?" + query):
            rows.append(dict(t=int(r[0]), o=float(r[1]), h=float(r[2]),
                             l=float(r[3]), c=float(r[4]), v=float(r[5])))
    elif ex == "BYBIT":
        d = _http_json(f"https://api.bybit.com/v5/market/kline?category=linear&symbol={sym}&interval=60&limit={limit}")
        for r in (d.get("result") or {}).get("list") or []:
            rows.append({
                "t": int(r[0]), "o": float(r[1]), "h": float(r[2]),
                "l": float(r[3]), "c": float(r[4]), "v": float(r[5]),
            })
        rows.sort(key=lambda x: x["t"])
    elif ex == "BITGET":
        d = _http_json(f"https://api.bitget.com/api/v2/mix/market/candles?symbol={sym}&granularity=1H&productType=USDT-FUTURES&limit={limit}")
        for r in d.get("data") or []:
            rows.append({
                "t": int(r[0]), "o": float(r[1]), "h": float(r[2]),
                "l": float(r[3]), "c": float(r[4]), "v": float(r[5]),
            })
        rows.sort(key=lambda x: x["t"])
    elif ex == "KUCOIN":
        d = _http_json(f"https://api-futures.kucoin.com/api/v1/kline/query?symbol={sym}&granularity=60")
        for r in (d.get("data") or [])[-limit:]:
            rows.append({
                "t": int(r[0]), "o": float(r[1]), "h": float(r[2]),
                "l": float(r[3]), "c": float(r[4]), "v": float(r[5]),
            })
        rows.sort(key=lambda x: x["t"])
    elif ex == "GATEIO":
        d = _http_json(f"https://api.gateio.ws/api/v4/futures/usdt/candlesticks?contract={sym}&interval=1h&limit={limit}")
        for r in d or []:
            rows.append({
                "t": int(r["t"]) * 1000, "o": float(r["o"]), "h": float(r["h"]),
                "l": float(r["l"]), "c": float(r["c"]), "v": float(r["v"]),
            })
        rows.sort(key=lambda x: x["t"])
    elif ex == "MEXC":
        d = _http_json(f"https://contract.mexc.com/api/v1/contract/kline/{sym}?interval=Min60")
        data = d.get("data") or {}
        ts = data.get("time") or []
        for t, o, h, l, c, v in zip(
            ts, data.get("open") or [], data.get("high") or [],
            data.get("low") or [], data.get("close") or [], data.get("vol") or [],
        ):
            rows.append({"t": int(t) * 1000, "o": float(o), "h": float(h), "l": float(l), "c": float(c), "v": float(v)})
        rows.sort(key=lambda x: x["t"])
        rows = rows[-limit:]
    elif ex == "HYPERLIQUID":
        coin = sym.split("-")[0]
        now_ms = int(time.time() * 1000)
        start_ms = now_ms - (limit * 3600 * 1000)
        d = _http_json(
            "https://api.hyperliquid.xyz/info",
            method="POST",
            body={"type": "candleSnapshot", "req": {"coin": coin, "interval": "1h", "startTime": start_ms, "endTime": now_ms}},
        )
        for r in d or []:
            rows.append({
                "t": int(r["t"]), "o": float(r["o"]), "h": float(r["h"]),
                "l": float(r["l"]), "c": float(r["c"]), "v": float(r["v"]),
            })
        rows.sort(key=lambda x: x["t"])
    else:
        raise ValueError(f"Unsupported exchange: {ex}")
    return rows


def compute_stage_b_features(candles: list[dict[str, float]]) -> dict[str, Any]:
    """Compute causal Stage B features (EMA20/50, RSI14, ATR14, RVOL20, directional outlook)."""
    if len(candles) < 30:
        return {"sufficient_history": False, "candle_count": len(candles), "outlook": "WAIT"}
    c = np.asarray([x["c"] for x in candles], dtype=np.float64)
    h = np.asarray([x["h"] for x in candles], dtype=np.float64)
    l = np.asarray([x["l"] for x in candles], dtype=np.float64)
    v = np.asarray([x["v"] for x in candles], dtype=np.float64)

    def _ema(arr: np.ndarray, span: int) -> float:
        alpha = 2.0 / (span + 1.0)
        val = float(arr[0])
        for x in arr[1:]:
            val = alpha * float(x) + (1.0 - alpha) * val
        return val

    ema20 = _ema(c, 20)
    ema50 = _ema(c, min(50, len(c)))
    diffs = np.diff(c[-15:])
    gains = np.where(diffs > 0, diffs, 0.0).mean()
    losses = np.where(diffs < 0, -diffs, 0.0).mean()
    rsi14 = 100.0 - (100.0 / (1.0 + gains / max(1e-12, losses)))
    tr = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    atr14 = float(np.mean(tr[-14:]))
    rvol20 = float(v[-1] / max(1e-12, np.mean(v[-21:-1]))) if len(v) >= 21 else 1.0

    if ema20 > ema50 and rsi14 > 52.0:
        outlook = "LONG"
    elif ema20 < ema50 and rsi14 < 48.0:
        outlook = "SHORT"
    else:
        outlook = "WAIT"

    return {
        "sufficient_history": len(candles) >= 50,
        "candle_count": len(candles),
        "last_close": round(float(c[-1]), 6),
        "last_candle_ts_ms": int(candles[-1]["t"]),
        "ema20": round(ema20, 6),
        "ema50": round(ema50, 6),
        "rsi14": round(rsi14, 2),
        "atr14": round(atr14, 6),
        "rvol20": round(rvol20, 3),
        "outlook": outlook,
    }


def run_multi_exchange_stage_b_probe(
    targets: list[tuple[str, str]] | None = None,
    *,
    persist: bool = True,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Fetch real H1 OHLCV & run causal Stage B features across all 6 non-Binance exchanges."""
    pairs = targets or [
        ("BYBIT", "BTCUSDT"),
        ("BITGET", "BTCUSDT"),
        ("KUCOIN", "XBTUSDTM"),
        ("GATEIO", "BTC_USDT"),
        ("MEXC", "BTC_USDT"),
        ("HYPERLIQUID", "BTC-USD"),
    ]
    t0 = time.perf_counter()
    results: list[dict[str, Any]] = []
    candle_rows: list[tuple[Any, ...]] = []
    now = datetime.now(UTC).isoformat()

    with ThreadPoolExecutor(max_workers=len(pairs)) as ex:
        futs = {ex.submit(fetch_venue_h1_candles, e, s, 100): (e, s, time.perf_counter()) for e, s in pairs}
        for fut in as_completed(futs):
            ex_name, sym, st = futs[fut]
            ms = round((time.perf_counter() - st) * 1000.0, 1)
            try:
                candles = fut.result()
                feats = compute_stage_b_features(candles)
                vk = f"{ex_name}:PERPETUAL:{sym}"
                for cnd in candles:
                    candle_rows.append((vk, "H1", int(cnd["t"]), cnd["o"], cnd["h"], cnd["l"], cnd["c"], cnd["v"], now))
                results.append({"exchange": ex_name, "symbol": sym, "status": "OK", "elapsed_ms": ms, **feats})
            except Exception as exc:
                results.append({"exchange": ex_name, "symbol": sym, "status": "FAILED", "elapsed_ms": ms, "error": str(exc)[:140]})

    if persist and candle_rows:
        conn = sqlite3.connect(str(db_path or DB_PATH), timeout=10.0)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.executescript(
                """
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
            conn.executemany(
                "INSERT OR REPLACE INTO cf_multi_exchange_candles "
                "(venue_key, timeframe, open_time_ms, open, high, low, close, volume, updated_at_utc) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                candle_rows,
            )
            conn.commit()
        finally:
            conn.close()

    results.sort(key=lambda r: r["exchange"])
    ok_cnt = sum(1 for r in results if r["status"] == "OK")
    return {
        "adapter_version": OHLCV_ADAPTER_VERSION,
        "exchanges_attempted": len(pairs),
        "exchanges_ok": ok_cnt,
        "candles_persisted": len(candle_rows),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "results": results,
        "safety_lock": dict(SAFETY_LOCK),
    }
