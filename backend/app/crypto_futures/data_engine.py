"""Binance USD-M USDT Perpetual Futures Data Engine (WS + REST + DuckDB).

Reuses BinanceFuturesConnector for base URL/rate-header conventions while adding:
- Strict PERPETUAL + USDT quote/margin + TRADING filtering (excludes TRADIFI_PERPETUAL,
  SETTLING, DELIVERY, USDC, COIN-M).
- Dynamic Tier 1 / Tier 2 / Tier 3 universe ranking by real liquidity, spread, trades & quality.
- Native asyncio WebSocket stream manager (`wss://fstream.binance.com`) with ping/pong,
  automatic exponential backoff reconnect, duplicate event prevention, stale-data detection,
  periodic REST reconciliation, and liquidation stream buffering (`!forceOrder@arr`).
- Closed-candle enforcement (`exclude_unclosed=True` default) to eliminate live-bar lookahead.
- DuckDB time-series persistence (`cf_candles`, `cf_oi_history`, `cf_funding_history`, `cf_liquidations`).
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from collections import deque
from datetime import UTC, datetime
from typing import Any

import duckdb
import httpx
import websockets
from loguru import logger

from app.crypto_futures.models import (
    CONTRACT_TYPE_TARGET,
    MARGIN_ASSET_TARGET,
    PROVIDER_ID,
    QUOTE_ASSET_TARGET,
    TF_BINANCE_MAP,
    TF_SECONDS_MAP,
    FuturesCandle,
    FuturesContractMeta,
    LiquidityTier,
)
from app.data_intelligence.connectors import USER_AGENT, BinanceFuturesConnector
from app.persistence.duckdb_store import DuckDBStore

FAPI_BASE = "https://fapi.binance.com"
FSTREAM_PUBLIC_BASE = "wss://fstream.binance.com/public/stream?streams="
FSTREAM_MARKET_BASE = "wss://fstream.binance.com/market/stream?streams="
WEIGHT_SOFT_CAP_1M = 1800
WEIGHT_HARD_LIMIT_1M = 2400
WS_STALE_SECONDS = 15.0
REST_QUOTE_STALE_SECONDS = 30.0
DUCKDB_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_candles (
    symbol VARCHAR,
    timeframe VARCHAR,
    open_time_ms BIGINT,
    close_time_ms BIGINT,
    timestamp_utc TIMESTAMP,
    open DOUBLE,
    high DOUBLE,
    low DOUBLE,
    close DOUBLE,
    volume DOUBLE,
    quote_volume DOUBLE,
    trades BIGINT,
    taker_buy_base_volume DOUBLE,
    taker_buy_quote_volume DOUBLE,
    is_closed BOOLEAN,
    provider VARCHAR,
    PRIMARY KEY (symbol, timeframe, open_time_ms)
);
CREATE TABLE IF NOT EXISTS cf_oi_history (
    symbol VARCHAR,
    period VARCHAR,
    timestamp_ms BIGINT,
    open_interest DOUBLE,
    open_interest_value DOUBLE,
    fetched_at_utc TIMESTAMP,
    PRIMARY KEY (symbol, period, timestamp_ms)
);
CREATE TABLE IF NOT EXISTS cf_funding_history (
    symbol VARCHAR,
    funding_time_ms BIGINT,
    funding_rate DOUBLE,
    mark_price DOUBLE,
    fetched_at_utc TIMESTAMP,
    PRIMARY KEY (symbol, funding_time_ms)
);
CREATE TABLE IF NOT EXISTS cf_liquidations (
    event_id VARCHAR PRIMARY KEY,
    symbol VARCHAR,
    side VARCHAR,
    order_type VARCHAR,
    price DOUBLE,
    avg_price DOUBLE,
    qty DOUBLE,
    notional_usd DOUBLE,
    event_time_ms BIGINT,
    timestamp_utc TIMESTAMP
);
"""


def _now_ms() -> int:
    return int(time.time() * 1000)


class RateLimitGuard:
    """Tracks Binance 1-minute request weight and enforces exponential backoff on 429/418."""

    def __init__(self, soft_cap: int = WEIGHT_SOFT_CAP_1M) -> None:
        self.soft_cap = soft_cap
        self.used_weight_1m: int = 0
        self.last_header_ts: float = 0.0
        self.backoff_until_ts: float = 0.0
        self.consecutive_errors: int = 0
        self.rate_limit_hits: int = 0
        self.outage_active: bool = False
        self.last_error: str | None = None

    def capture_headers(self, headers: Any) -> None:
        w = headers.get("x-mbx-used-weight-1m") or headers.get("X-MBX-USED-WEIGHT-1M")
        if w is not None:
            try:
                self.used_weight_1m = int(w)
                self.last_header_ts = time.monotonic()
            except ValueError:
                pass

    async def before_request(self) -> None:
        now = time.monotonic()
        if self.backoff_until_ts > now:
            await asyncio.sleep(min(self.backoff_until_ts - now, 10.0))
        if self.last_header_ts > 0 and (now - self.last_header_ts) < 60.0:
            if self.used_weight_1m >= self.soft_cap:
                await asyncio.sleep(1.5)

    def on_success(self) -> None:
        self.consecutive_errors = 0
        self.outage_active = False

    def on_status(self, status_code: int, retry_after_hdr: str | None = None) -> float:
        if status_code in (418, 429):
            self.rate_limit_hits += 1
            wait = 5.0
            if retry_after_hdr:
                try:
                    wait = max(wait, float(retry_after_hdr))
                except ValueError:
                    pass
            wait = min(wait * (2 ** min(self.consecutive_errors, 3)), 60.0)
            self.consecutive_errors += 1
            self.backoff_until_ts = time.monotonic() + wait
            self.last_error = f"HTTP {status_code} rate limit; backing off {wait:.1f}s"
            return wait
        if status_code >= 500:
            self.consecutive_errors += 1
            wait = min(0.8 * (2 ** min(self.consecutive_errors, 4)), 15.0)
            if self.consecutive_errors >= 5:
                self.outage_active = True
            self.backoff_until_ts = time.monotonic() + wait
            self.last_error = f"HTTP {status_code} upstream error"
            return wait
        return 0.0

    def status_dict(self) -> dict[str, Any]:
        return {
            "used_weight_1m": self.used_weight_1m,
            "soft_cap_1m": self.soft_cap,
            "hard_limit_1m": WEIGHT_HARD_LIMIT_1M,
            "rate_limit_hits": self.rate_limit_hits,
            "consecutive_errors": self.consecutive_errors,
            "outage_active": self.outage_active,
            "backoff_remaining_s": round(max(0.0, self.backoff_until_ts - time.monotonic()), 2),
            "last_error": self.last_error,
        }


class BinanceFuturesWSManager:
    """Real-time Binance USD-M Futures dual WebSocket manager (/public/stream + /market/stream).

    Binance USD-M Futures separates:
    - /public/stream: high-frequency order book (`@bookTicker`, `@depth20@500ms`)
    - /market/stream: market & derivatives feeds (`!markPrice@arr@1s`, `@aggTrade`, `!forceOrder@arr`)
    """

    def __init__(self, on_liquidation: Any = None, max_symbols: int = 12) -> None:
        self.max_symbols = max_symbols
        self._on_liquidation = on_liquidation
        self.subscribed_symbols: list[str] = []
        self._public_task: asyncio.Task[None] | None = None
        self._market_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._last_start_mono: float = 0.0
        self.public_connected: bool = False
        self.market_connected: bool = False
        self.transport_mode: str = "DISCONNECTED"
        self.reconnect_count: int = 0
        self.messages_received: int = 0
        self.duplicates_dropped: int = 0
        self.last_message_utc: str | None = None
        self.last_message_mono: float = 0.0
        self.last_error: str | None = None
        self.last_ping_pong_ok: bool = False
        self.streams_active: list[str] = []
        self.liquidation_events_received: int = 0
        # Live caches (keyed strictly by Futures USDT perpetual symbol)
        self.book_tickers: dict[str, dict[str, Any]] = {}
        self.mark_prices: dict[str, dict[str, Any]] = {}
        self.orderbooks: dict[str, dict[str, Any]] = {}
        self.agg_trades: dict[str, deque[dict[str, Any]]] = {}
        self.liquidations: deque[dict[str, Any]] = deque(maxlen=500)
        self._last_book_update_id: dict[str, int] = {}
        self._last_agg_id: dict[str, int] = {}
        self._last_liq_key: set[str] = set()
        self._last_liq_fifo: deque[str] = deque(maxlen=1000)

    @property
    def connected(self) -> bool:
        return self.public_connected or self.market_connected

    def build_stream_urls(self, symbols: list[str]) -> tuple[str, list[str], str, list[str]]:
        syms = [s.lower() for s in symbols[: self.max_symbols]]
        pub_streams: list[str] = []
        mkt_streams: list[str] = ["!markPrice@arr@1s", "!forceOrder@arr"]
        for s in syms:
            # depth20@500ms delivers L2 depth + 2 Hz top-of-book bid/ask without
            # saturating the asyncio event loop with 1,000+ msg/s @bookTicker bursts.
            pub_streams.append(f"{s}@depth20@500ms")
            mkt_streams.append(f"{s}@aggTrade")
        return (
            FSTREAM_PUBLIC_BASE + "/".join(pub_streams),
            pub_streams,
            FSTREAM_MARKET_BASE + "/".join(mkt_streams),
            mkt_streams,
        )

    def start(self, symbols: list[str]) -> None:
        cleaned = list(dict.fromkeys(s.upper() for s in symbols if s))[: self.max_symbols]
        if not cleaned:
            return
        tasks_alive = (
            self._public_task is not None and not self._public_task.done()
            and self._market_task is not None and not self._market_task.done()
        )
        # Avoid socket churn when universe ranking shuffles slightly
        if tasks_alive and (set(cleaned) == set(self.subscribed_symbols) or (time.monotonic() - self._last_start_mono) < 300.0):
            return
        self.stop()
        self.subscribed_symbols = cleaned
        self._last_start_mono = time.monotonic()
        self._stop_event = asyncio.Event()
        pub_url, pub_streams, mkt_url, mkt_streams = self.build_stream_urls(cleaned)
        self.streams_active = pub_streams + mkt_streams
        self._public_task = asyncio.create_task(self._run_socket("public", pub_url), name="binance_futures_ws_public")
        self._market_task = asyncio.create_task(self._run_socket("market", mkt_url), name="binance_futures_ws_market")

    def stop(self) -> None:
        self._stop_event.set()
        for t in (self._public_task, self._market_task):
            if t is not None and not t.done():
                t.cancel()
        self.public_connected = False
        self.market_connected = False
        self.transport_mode = "STOPPED"

    def _handle_payload(self, stream_name: str, data: dict[str, Any]) -> None:
        now_mono = time.monotonic()
        now_iso = datetime.now(UTC).isoformat()
        self.messages_received += 1
        self.last_message_mono = now_mono
        self.last_message_utc = now_iso

        ev = data.get("e")
        if ev == "bookTicker" or stream_name.endswith("@bookTicker"):
            sym = str(data.get("s") or "").upper()
            uid = int(data.get("u") or 0)
            if uid and self._last_book_update_id.get(sym, -1) >= uid:
                self.duplicates_dropped += 1
                return
            if uid:
                self._last_book_update_id[sym] = uid
            ev_ms = int(data.get("E") or data.get("T") or _now_ms())
            self.book_tickers[sym] = {
                "symbol": sym,
                "bid": float(data["b"]),
                "bid_qty": float(data["B"]),
                "ask": float(data["a"]),
                "ask_qty": float(data["A"]),
                "update_id": uid,
                "event_time_ms": ev_ms,
                "event_time_utc": datetime.fromtimestamp(ev_ms / 1000, tz=UTC).isoformat(),
                "received_mono": now_mono,
                "source": "WS_BOOK_TICKER",
            }
        elif ev == "markPriceUpdate" or "@markPrice" in stream_name:
            sym = str(data.get("s") or "").upper()
            ev_ms = int(data.get("E") or _now_ms())
            nft_ms = int(data.get("T") or 0)
            self.mark_prices[sym] = {
                "symbol": sym,
                "mark_price": float(data["p"]),
                "index_price": float(data["i"]),
                "estimated_settle_price": float(data.get("P") or 0.0) or None,
                "funding_rate": float(data.get("r") or 0.0),
                "next_funding_time_ms": nft_ms or None,
                "next_funding_time_utc": datetime.fromtimestamp(nft_ms / 1000, tz=UTC).isoformat() if nft_ms else None,
                "event_time_ms": ev_ms,
                "event_time_utc": datetime.fromtimestamp(ev_ms / 1000, tz=UTC).isoformat(),
                "received_mono": now_mono,
                "source": "WS_MARK_PRICE",
            }
        elif ev == "aggTrade" or stream_name.endswith("@aggTrade"):
            sym = str(data.get("s") or "").upper()
            aid = int(data.get("a") or 0)
            if aid and self._last_agg_id.get(sym, -1) >= aid:
                self.duplicates_dropped += 1
                return
            if aid:
                self._last_agg_id[sym] = aid
            dq = self.agg_trades.setdefault(sym, deque(maxlen=400))
            p = float(data["p"])
            q = float(data["q"])
            dq.append({
                "agg_id": aid,
                "price": p,
                "qty": q,
                "notional_usd": p * q,
                "is_buyer_maker": bool(data.get("m", False)),  # m=True => taker SELL
                "event_time_ms": int(data.get("T") or data.get("E") or _now_ms()),
                "received_mono": now_mono,
            })
        elif ev == "depthUpdate" or "@depth" in stream_name:
            sym = str(data.get("s") or stream_name.split("@")[0]).upper()
            bids = [[float(p), float(q)] for p, q in (data.get("b") or data.get("bids") or [])]
            asks = [[float(p), float(q)] for p, q in (data.get("a") or data.get("asks") or [])]
            if bids or asks:
                ev_ms = int(data.get("E") or data.get("T") or _now_ms())
                uid = int(data.get("u") or data.get("lastUpdateId") or 0)
                self.orderbooks[sym] = {
                    "symbol": sym,
                    "bids": bids[:20],
                    "asks": asks[:20],
                    "last_update_id": uid,
                    "event_time_ms": ev_ms,
                    "received_mono": now_mono,
                    "source": "WS_DEPTH20",
                }
                if bids and asks and bids[0][0] > 0 and asks[0][0] > 0:
                    self.book_tickers[sym] = {
                        "symbol": sym,
                        "bid": bids[0][0],
                        "bid_qty": bids[0][1],
                        "ask": asks[0][0],
                        "ask_qty": asks[0][1],
                        "update_id": uid,
                        "event_time_ms": ev_ms,
                        "event_time_utc": datetime.fromtimestamp(ev_ms / 1000, tz=UTC).isoformat(),
                        "received_mono": now_mono,
                        "source": "WS_DEPTH20_TOB",
                    }
        elif ev == "forceOrder" or "forceOrder" in stream_name:
            o = data.get("o") or {}
            sym = str(o.get("s") or "").upper()
            ev_ms = int(o.get("T") or data.get("E") or _now_ms())
            price = float(o.get("p") or 0.0)
            avg_p = float(o.get("ap") or price or 0.0)
            qty = float(o.get("q") or 0.0)
            side = str(o.get("S") or "UNKNOWN").upper()
            dedup_key = f"{sym}|{side}|{ev_ms}|{price}|{qty}"
            if dedup_key in self._last_liq_key:
                self.duplicates_dropped += 1
                return
            self._last_liq_key.add(dedup_key)
            if len(self._last_liq_fifo) == self._last_liq_fifo.maxlen:
                oldest = self._last_liq_fifo.popleft()
                self._last_liq_key.discard(oldest)
            self._last_liq_fifo.append(dedup_key)
            rec = {
                "event_id": dedup_key,
                "symbol": sym,
                "side": side,  # SELL = long liquidated; BUY = short liquidated
                "order_type": str(o.get("o") or "LIMIT"),
                "price": price,
                "avg_price": avg_p,
                "qty": qty,
                "notional_usd": round(avg_p * qty, 2),
                "event_time_ms": ev_ms,
                "timestamp_utc": datetime.fromtimestamp(ev_ms / 1000, tz=UTC).isoformat(),
            }
            self.liquidations.append(rec)
            self.liquidation_events_received += 1
            if self._on_liquidation is not None:
                try:
                    self._on_liquidation(rec)
                except Exception:
                    pass

    async def _run_socket(self, kind: str, url: str) -> None:
        backoff = 1.0
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(
                    url,
                    open_timeout=10,
                    close_timeout=4,
                    ping_interval=30,
                    ping_timeout=30,
                    max_size=2**22,
                ) as ws:
                    if kind == "public":
                        self.public_connected = True
                    else:
                        self.market_connected = True
                    self.transport_mode = "WS_LIVE"
                    self.last_ping_pong_ok = True
                    self.last_error = None
                    backoff = 1.0
                    logger.info("BinanceFuturesWSManager[{}] connected ({} syms).", kind, len(self.subscribed_symbols))
                    while not self._stop_event.is_set():
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=25.0)
                        except TimeoutError:
                            pong_waiter = await ws.ping()
                            await asyncio.wait_for(pong_waiter, timeout=8.0)
                            self.last_ping_pong_ok = True
                            continue
                        try:
                            msg = json.loads(raw)
                        except Exception:
                            continue
                        stream_name = str(msg.get("stream") or "")
                        data = msg.get("data", msg)
                        if isinstance(data, list):
                            for item in data:
                                if isinstance(item, dict):
                                    self._handle_payload(stream_name, item)
                        elif isinstance(data, dict):
                            self._handle_payload(stream_name, data)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                if kind == "public":
                    self.public_connected = False
                else:
                    self.market_connected = False
                self.transport_mode = "WS_LIVE" if self.connected else "REST_FALLBACK"
                self.last_error = f"[{kind}] {type(exc).__name__}: {str(exc)[:160]}"
                self.reconnect_count += 1
                logger.warning("BinanceFuturesWSManager[{}] reconnect #{} after: {}", kind, self.reconnect_count, self.last_error)
                backoff_jittered = backoff * random.uniform(0.75, 1.25)
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=backoff_jittered)
                except TimeoutError:
                    pass
                backoff = min(backoff * 2.0, 60.0)
        if kind == "public":
            self.public_connected = False
        else:
            self.market_connected = False

    def fresh_book_ticker(self, symbol: str, max_age_sec: float = WS_STALE_SECONDS) -> dict[str, Any] | None:
        d = self.book_tickers.get(symbol.upper())
        if d is None:
            return None
        age = time.monotonic() - float(d.get("received_mono") or 0.0)
        if age <= max_age_sec:
            return {**d, "age_seconds": round(age, 2), "is_stale": False}
        return None

    def fresh_mark_price(self, symbol: str, max_age_sec: float = WS_STALE_SECONDS) -> dict[str, Any] | None:
        d = self.mark_prices.get(symbol.upper())
        if d is None:
            return None
        age = time.monotonic() - float(d.get("received_mono") or 0.0)
        if age <= max_age_sec:
            return {**d, "age_seconds": round(age, 2), "is_stale": False}
        return None

    def fresh_orderbook(self, symbol: str, max_age_sec: float = WS_STALE_SECONDS) -> dict[str, Any] | None:
        d = self.orderbooks.get(symbol.upper())
        if d is None:
            return None
        age = time.monotonic() - float(d.get("received_mono") or 0.0)
        if age <= max_age_sec:
            return {**d, "age_seconds": round(age, 2), "is_stale": False}
        return None

    def recent_liquidations(self, symbol: str | None = None, window_sec: float = 3600.0) -> list[dict[str, Any]]:
        cutoff_ms = _now_ms() - int(window_sec * 1000)
        sym_u = symbol.upper() if symbol else None
        return [
            e for e in self.liquidations
            if e["event_time_ms"] >= cutoff_ms and (sym_u is None or e["symbol"] == sym_u)
        ]

    def status(self) -> dict[str, Any]:
        age = (time.monotonic() - self.last_message_mono) if self.last_message_mono > 0 else None
        stale = age is None or age > WS_STALE_SECONDS
        effective = "WS_LIVE" if (self.connected and not stale) else ("WS_STALE" if self.connected else self.transport_mode)
        return {
            "connected": self.connected,
            "public_connected": self.public_connected,
            "market_connected": self.market_connected,
            "effective_state": effective,
            "transport_mode": self.transport_mode,
            "subscribed_symbols": self.subscribed_symbols,
            "streams_count": len(self.streams_active),
            "messages_received": self.messages_received,
            "duplicates_dropped": self.duplicates_dropped,
            "reconnect_count": self.reconnect_count,
            "last_ping_pong_ok": self.last_ping_pong_ok,
            "last_message_utc": self.last_message_utc,
            "seconds_since_last_message": round(age, 2) if age is not None else None,
            "is_stale": stale,
            "book_tickers_cached": len(self.book_tickers),
            "mark_prices_cached": len(self.mark_prices),
            "orderbooks_cached": len(self.orderbooks),
            "liquidations_buffered": len(self.liquidations),
            "last_error": self.last_error,
        }


class BinanceFuturesDataEngine:
    """Authoritative USD-M USDT Perpetual market data engine (WS primary + REST reconciliation)."""

    def __init__(self, duckdb_store: DuckDBStore | None = None, ws_max_symbols: int = 12) -> None:
        self.connector = BinanceFuturesConnector()
        self.duckdb = duckdb_store
        self.rate_guard = RateLimitGuard()
        self.ws = BinanceFuturesWSManager(on_liquidation=self._persist_liquidation, max_symbols=ws_max_symbols)
        self.universe: dict[str, FuturesContractMeta] = {}
        self.excluded_contracts_summary: dict[str, int] = {}
        self.last_universe_refresh_utc: str | None = None
        self.last_reconcile_utc: str | None = None
        self.rest_requests_total: int = 0
        self.rest_failures_total: int = 0
        self._duck_ready = False

    def _ensure_duckdb(self) -> bool:
        if self.duckdb is None:
            return False
        if self._duck_ready:
            return True
        try:
            self.duckdb.db_path.parent.mkdir(parents=True, exist_ok=True)
            with duckdb.connect(str(self.duckdb.db_path)) as conn:
                conn.execute(DUCKDB_SCHEMA_SQL)
            self._duck_ready = True
            return True
        except Exception as exc:
            logger.warning("cf DuckDB schema init warning: {}", exc)
            return False

    def _persist_liquidation(self, rec: dict[str, Any]) -> None:
        if not self._ensure_duckdb() or self.duckdb is None:
            return
        try:
            with duckdb.connect(str(self.duckdb.db_path)) as conn:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO cf_liquidations
                    (event_id, symbol, side, order_type, price, avg_price, qty, notional_usd, event_time_ms, timestamp_utc)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        rec["event_id"], rec["symbol"], rec["side"], rec["order_type"],
                        rec["price"], rec["avg_price"], rec["qty"], rec["notional_usd"],
                        rec["event_time_ms"], rec["timestamp_utc"],
                    ],
                )
        except Exception:
            pass

    def persist_candles(self, candles: list[FuturesCandle]) -> None:
        if not candles or not self._ensure_duckdb() or self.duckdb is None:
            return
        try:
            import pandas as pd

            df = pd.DataFrame([
                {
                    "symbol": c.symbol, "timeframe": c.timeframe,
                    "open_time_ms": c.open_time_ms, "close_time_ms": c.close_time_ms,
                    "timestamp_utc": pd.Timestamp(c.timestamp_utc).tz_convert("UTC").tz_localize(None),
                    "open": c.open, "high": c.high, "low": c.low, "close": c.close,
                    "volume": c.volume, "quote_volume": c.quote_volume, "trades": c.trades,
                    "taker_buy_base_volume": c.taker_buy_base_volume,
                    "taker_buy_quote_volume": c.taker_buy_quote_volume,
                    "is_closed": c.is_closed, "provider": c.provider,
                }
                for c in candles
            ])
            with duckdb.connect(str(self.duckdb.db_path)) as conn:
                conn.register("_cf_candles_tmp", df)
                conn.execute("INSERT OR REPLACE INTO cf_candles SELECT * FROM _cf_candles_tmp")
        except Exception as exc:
            logger.debug("cf_candles persist warning: {}", exc)

    def persist_oi_history(self, symbol: str, period: str, rows: list[dict[str, Any]]) -> None:
        if not rows or not self._ensure_duckdb() or self.duckdb is None:
            return
        try:
            import pandas as pd

            now_ts = pd.Timestamp.now("UTC").tz_localize(None)
            data = [
                {
                    "symbol": symbol.upper(),
                    "period": period,
                    "timestamp_ms": int(r["timestamp"]),
                    "open_interest": float(r["sumOpenInterest"]),
                    "open_interest_value": float(r["sumOpenInterestValue"]),
                    "fetched_at_utc": now_ts,
                }
                for r in rows
                if r.get("timestamp") is not None and r.get("sumOpenInterest") is not None
            ]
            if not data:
                return
            df = pd.DataFrame(data)
            with duckdb.connect(str(self.duckdb.db_path)) as conn:
                conn.register("_cf_oi_tmp", df)
                conn.execute("INSERT OR REPLACE INTO cf_oi_history SELECT * FROM _cf_oi_tmp")
        except Exception as exc:
            logger.debug("cf_oi_history persist warning: {}", exc)

    def persist_funding_history(self, symbol: str, rows: list[dict[str, Any]]) -> None:
        if not rows or not self._ensure_duckdb() or self.duckdb is None:
            return
        try:
            import pandas as pd

            now_ts = pd.Timestamp.now("UTC").tz_localize(None)
            data = [
                {
                    "symbol": symbol.upper(),
                    "funding_time_ms": int(r["fundingTime"]),
                    "funding_rate": float(r["fundingRate"]),
                    "mark_price": float(r["markPrice"]) if r.get("markPrice") not in (None, "") else None,
                    "fetched_at_utc": now_ts,
                }
                for r in rows
                if r.get("fundingTime") is not None and r.get("fundingRate") is not None
            ]
            if not data:
                return
            df = pd.DataFrame(data)
            with duckdb.connect(str(self.duckdb.db_path)) as conn:
                conn.register("_cf_fund_tmp", df)
                conn.execute("INSERT OR REPLACE INTO cf_funding_history SELECT * FROM _cf_fund_tmp")
        except Exception as exc:
            logger.debug("cf_funding_history persist warning: {}", exc)

    def _new_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(12.0, connect=6.0),
            headers={"User-Agent": USER_AGENT},
        )

    async def _get_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        client: httpx.AsyncClient | None = None,
        attempts: int = 2,
    ) -> Any:
        owns = client is None
        c = client or self._new_client()
        url = f"{FAPI_BASE}{path}"
        last_exc: Exception | None = None
        try:
            for idx in range(attempts):
                await self.rate_guard.before_request()
                self.rest_requests_total += 1
                try:
                    r = await c.get(url, params=params or {})
                    self.rate_guard.capture_headers(r.headers)
                    if r.status_code == 200:
                        self.rate_guard.on_success()
                        return r.json()
                    wait = self.rate_guard.on_status(r.status_code, r.headers.get("retry-after"))
                    last_exc = RuntimeError(f"HTTP {r.status_code} on {path}: {r.text[:160]}")
                    if r.status_code in (400, 401, 403, 404):
                        raise last_exc
                    if idx + 1 < attempts:
                        await asyncio.sleep(max(0.5, wait))
                except Exception as exc:
                    last_exc = exc
                    if isinstance(exc, RuntimeError) and any(f"HTTP {code}" in str(exc) for code in (400, 401, 403, 404)):
                        break
                    if idx + 1 < attempts:
                        await asyncio.sleep(0.7 * (idx + 1))
            self.rest_failures_total += 1
            assert last_exc is not None
            raise last_exc
        finally:
            if owns:
                await c.aclose()

    async def refresh_universe(
        self,
        *,
        tier1_count: int = 15,
        tier2_count: int = 40,
        start_ws: bool = True,
    ) -> dict[str, Any]:
        """Discover all eligible Binance USD-M USDT Perpetual contracts & rank into Tier 1/2/3."""
        async with self._new_client() as client:
            info = await self._get_json("/fapi/v1/exchangeInfo", client=client)
            tickers_raw, book_raw, prem_raw = await asyncio.gather(
                self._get_json("/fapi/v1/ticker/24hr", client=client),
                self._get_json("/fapi/v1/ticker/bookTicker", client=client),
                self._get_json("/fapi/v1/premiumIndex", client=client),
                return_exceptions=True,
            )

        tickers = {str(x["symbol"]).upper(): x for x in (tickers_raw if isinstance(tickers_raw, list) else []) if x.get("symbol")}
        books = {str(x["symbol"]).upper(): x for x in (book_raw if isinstance(book_raw, list) else []) if x.get("symbol")}
        prems = {str(x["symbol"]).upper(): x for x in (prem_raw if isinstance(prem_raw, list) else []) if x.get("symbol")}

        excluded: dict[str, int] = {}
        new_uni: dict[str, FuturesContractMeta] = {}
        now_ms = _now_ms()
        now_iso = datetime.now(UTC).isoformat()

        for s in info.get("symbols", []):
            ct = str(s.get("contractType") or "UNKNOWN")
            qa = str(s.get("quoteAsset") or "UNKNOWN")
            ma = str(s.get("marginAsset") or "UNKNOWN")
            st = str(s.get("status") or "UNKNOWN")
            if ct != CONTRACT_TYPE_TARGET or qa != QUOTE_ASSET_TARGET or ma != MARGIN_ASSET_TARGET or st != "TRADING":
                key = f"{ct}:{qa}:{st}"
                excluded[key] = excluded.get(key, 0) + 1
                continue

            sym = str(s["symbol"]).upper()
            filters = {f.get("filterType"): f for f in s.get("filters", []) if isinstance(f, dict)}
            pf = filters.get("PRICE_FILTER") or {}
            ls = filters.get("LOT_SIZE") or {}
            nt = filters.get("MIN_NOTIONAL") or {}
            tk = tickers.get(sym) or {}
            bk = books.get(sym) or {}
            pm = prems.get(sym) or {}

            bid = float(bk["bidPrice"]) if bk.get("bidPrice") not in (None, "", "0") else None
            ask = float(bk["askPrice"]) if bk.get("askPrice") not in (None, "", "0") else None
            spread_bps: float | None = None
            if bid and ask and ask >= bid and bid > 0:
                mid = (bid + ask) * 0.5
                spread_bps = round(((ask - bid) / mid) * 10000.0, 3)

            last_px = float(tk["lastPrice"]) if tk.get("lastPrice") not in (None, "") else None
            hi_24 = float(tk["highPrice"]) if tk.get("highPrice") not in (None, "") else None
            lo_24 = float(tk["lowPrice"]) if tk.get("lowPrice") not in (None, "") else None
            rng_vol = round(((hi_24 - lo_24) / lo_24) * 100.0, 3) if (hi_24 and lo_24 and lo_24 > 0) else None
            qv = float(tk.get("quoteVolume") or 0.0)
            tc = int(tk.get("count") or 0)
            ts_ms = int(bk.get("time") or tk.get("closeTime") or 0)
            age_s = round(max(0.0, (now_ms - ts_ms) / 1000.0), 2) if ts_ms else None

            # Data quality score (0..1)
            q_score = 0.0
            if bid and ask and ask >= bid:
                q_score += 0.35
            if qv > 0 and tc > 0:
                q_score += 0.25
            if pm.get("markPrice") not in (None, ""):
                q_score += 0.20
            if age_s is not None and age_s <= REST_QUOTE_STALE_SECONDS:
                q_score += 0.20
            elif age_s is not None and age_s <= 120.0:
                q_score += 0.10

            # Liquidity score balances quote volume, trade activity, spread tightness & quality
            vol_comp = min(1.0, max(0.0, (qv / 250_000_000.0) ** 0.35)) if qv > 0 else 0.0
            trd_comp = min(1.0, max(0.0, (tc / 500_000.0) ** 0.35)) if tc > 0 else 0.0
            spr_comp = (
                max(0.0, min(1.0, 1.0 - (spread_bps / 25.0)))
                if spread_bps is not None
                else 0.0
            )
            liq_score = round((0.40 * vol_comp + 0.20 * trd_comp + 0.25 * spr_comp + 0.15 * q_score) * 100.0, 2)

            state = "LIVE" if (age_s is not None and age_s <= REST_QUOTE_STALE_SECONDS and bid and ask) else "STALE"
            new_uni[sym] = FuturesContractMeta(
                symbol=sym,
                base_asset=str(s.get("baseAsset") or ""),
                price_precision=int(s.get("pricePrecision") or 2),
                quantity_precision=int(s.get("quantityPrecision") or 3),
                tick_size=float(pf.get("tickSize") or 0.0) or None,
                step_size=float(ls.get("stepSize") or 0.0) or None,
                min_qty=float(ls.get("minQty") or 0.0) or None,
                max_qty=float(ls.get("maxQty") or 0.0) or None,
                min_notional=float(nt.get("notional") or 0.0) or None,
                onboard_date_ms=int(s.get("onboardDate") or 0) or None,
                last_price=last_px,
                bid=bid,
                ask=ask,
                spread_bps=spread_bps,
                quote_volume_24h=round(qv, 2),
                trade_count_24h=tc,
                price_change_pct_24h=float(tk.get("priceChangePercent") or 0.0),
                high_24h=hi_24,
                low_24h=lo_24,
                range_volatility_pct_24h=rng_vol,
                mark_price=float(pm["markPrice"]) if pm.get("markPrice") not in (None, "") else None,
                index_price=float(pm["indexPrice"]) if pm.get("indexPrice") not in (None, "") else None,
                funding_rate=float(pm["lastFundingRate"]) if pm.get("lastFundingRate") not in (None, "") else None,
                data_quality_score=round(q_score, 3),
                liquidity_score=liq_score,
                data_state=state,
                freshness_seconds=age_s,
                quote_timestamp_utc=datetime.fromtimestamp(ts_ms / 1000, tz=UTC).isoformat() if ts_ms else None,
                updated_at_utc=now_iso,
            )

        # Assign dynamic tiers by liquidity_score descending (zero hardcoded tickers!)
        ranked = sorted(new_uni.values(), key=lambda m: (-m.liquidity_score, -m.quote_volume_24h, m.symbol))
        for idx, meta in enumerate(ranked):
            if idx < tier1_count:
                meta.liquidity_tier = LiquidityTier.TIER_1
            elif idx < tier1_count + tier2_count:
                meta.liquidity_tier = LiquidityTier.TIER_2
            else:
                meta.liquidity_tier = LiquidityTier.TIER_3

        self.universe = {m.symbol: m for m in ranked}
        self.excluded_contracts_summary = excluded
        self.last_universe_refresh_utc = now_iso
        self.last_reconcile_utc = now_iso

        if start_ws and ranked:
            ws_syms = [m.symbol for m in ranked[: min(len(ranked), self.ws.max_symbols)]]
            self.ws.start(ws_syms)

        return {
            "eligible_count": len(self.universe),
            "tier_1_count": sum(1 for m in ranked if m.liquidity_tier == LiquidityTier.TIER_1),
            "tier_2_count": sum(1 for m in ranked if m.liquidity_tier == LiquidityTier.TIER_2),
            "tier_3_count": sum(1 for m in ranked if m.liquidity_tier == LiquidityTier.TIER_3),
            "excluded_summary": excluded,
            "top_10": [m.symbol for m in ranked[:10]],
            "refreshed_at_utc": now_iso,
        }

    def list_universe(
        self,
        *,
        tier: str | None = None,
        search: str | None = None,
        limit: int = 200,
    ) -> list[FuturesContractMeta]:
        items = list(self.universe.values())
        if tier and tier.upper() != "ALL":
            t_up = tier.upper()
            items = [m for m in items if m.liquidity_tier.value == t_up]
        if search:
            q = search.strip().upper()
            items = [m for m in items if q in m.symbol]
        # Overlay fresh WS values where available without marking stale cache as live
        for m in items:
            bt = self.ws.fresh_book_ticker(m.symbol)
            if bt is not None:
                m.bid = bt["bid"]
                m.ask = bt["ask"]
                mid = (bt["bid"] + bt["ask"]) * 0.5
                m.spread_bps = round(((bt["ask"] - bt["bid"]) / mid) * 10000.0, 3) if mid > 0 else m.spread_bps
                m.freshness_seconds = bt["age_seconds"]
                m.quote_timestamp_utc = bt["event_time_utc"]
                m.data_state = "WS_LIVE"
            mp = self.ws.fresh_mark_price(m.symbol)
            if mp is not None:
                m.mark_price = mp["mark_price"]
                m.index_price = mp["index_price"]
                m.funding_rate = mp["funding_rate"]
        items.sort(key=lambda m: (-m.liquidity_score, -m.quote_volume_24h, m.symbol))
        return items[:limit]

    async def get_live_quote(self, symbol: str, *, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
        """Return fresh WS book ticker + mark price if healthy, else REST fallback with explicit provenance."""
        sym = symbol.upper()
        bt = self.ws.fresh_book_ticker(sym)
        mp = self.ws.fresh_mark_price(sym)
        if bt is not None:
            mid = (bt["bid"] + bt["ask"]) * 0.5
            return {
                "symbol": sym,
                "provider": PROVIDER_ID,
                "contract_type": CONTRACT_TYPE_TARGET,
                "bid": bt["bid"],
                "ask": bt["ask"],
                "bid_qty": bt["bid_qty"],
                "ask_qty": bt["ask_qty"],
                "mid": mid,
                "spread_abs": bt["ask"] - bt["bid"],
                "spread_bps": round(((bt["ask"] - bt["bid"]) / mid) * 10000.0, 3) if mid > 0 else None,
                "mark_price": mp["mark_price"] if mp else None,
                "index_price": mp["index_price"] if mp else None,
                "funding_rate": mp["funding_rate"] if mp else None,
                "event_time_utc": bt["event_time_utc"],
                "freshness_seconds": bt["age_seconds"],
                "transport": "WS_LIVE",
                "data_state": "LIVE",
            }
        # REST fallback
        owns = client is None
        c = client or self._new_client()
        try:
            b_data, p_data = await asyncio.gather(
                self._get_json("/fapi/v1/ticker/bookTicker", {"symbol": sym}, client=c),
                self._get_json("/fapi/v1/premiumIndex", {"symbol": sym}, client=c),
            )
            bid = float(b_data["bidPrice"])
            ask = float(b_data["askPrice"])
            mid = (bid + ask) * 0.5
            ts_ms = int(b_data.get("time") or _now_ms())
            age = max(0.0, (_now_ms() - ts_ms) / 1000.0)
            state = "LIVE" if age <= REST_QUOTE_STALE_SECONDS else "STALE"
            return {
                "symbol": sym,
                "provider": PROVIDER_ID,
                "contract_type": CONTRACT_TYPE_TARGET,
                "bid": bid,
                "ask": ask,
                "bid_qty": float(b_data.get("bidQty") or 0.0),
                "ask_qty": float(b_data.get("askQty") or 0.0),
                "mid": mid,
                "spread_abs": ask - bid,
                "spread_bps": round(((ask - bid) / mid) * 10000.0, 3) if mid > 0 else None,
                "mark_price": float(p_data["markPrice"]) if p_data.get("markPrice") not in (None, "") else None,
                "index_price": float(p_data["indexPrice"]) if p_data.get("indexPrice") not in (None, "") else None,
                "funding_rate": float(p_data["lastFundingRate"]) if p_data.get("lastFundingRate") not in (None, "") else None,
                "event_time_utc": datetime.fromtimestamp(ts_ms / 1000, tz=UTC).isoformat(),
                "freshness_seconds": round(age, 2),
                "transport": "REST_FALLBACK",
                "data_state": state,
            }
        finally:
            if owns:
                await c.aclose()

    async def fetch_candles(
        self,
        symbol: str,
        timeframe: str = "M15",
        limit: int = 200,
        *,
        exclude_unclosed: bool = True,
        client: httpx.AsyncClient | None = None,
        persist: bool = True,
    ) -> list[FuturesCandle]:
        sym = symbol.upper()
        tf = timeframe.upper()
        interval = TF_BINANCE_MAP.get(tf)
        if not interval:
            raise ValueError(f"Unsupported Futures timeframe: {tf}")
        # Request +1 bar when filtering unclosed so caller receives `limit` closed bars
        req_limit = min(1500, limit + (1 if exclude_unclosed else 0))
        rows = await self._get_json(
            "/fapi/v1/klines",
            {"symbol": sym, "interval": interval, "limit": req_limit},
            client=client,
        )
        now_ms = _now_ms()
        candles: list[FuturesCandle] = []
        for row in rows:
            ot = int(row[0])
            ct = int(row[6])
            is_closed = ct <= now_ms
            if exclude_unclosed and not is_closed:
                continue
            candles.append(
                FuturesCandle(
                    symbol=sym,
                    timeframe=tf,
                    open_time_ms=ot,
                    close_time_ms=ct,
                    timestamp_utc=datetime.fromtimestamp(ot / 1000, tz=UTC).isoformat(),
                    open=float(row[1]),
                    high=float(row[2]),
                    low=float(row[3]),
                    close=float(row[4]),
                    volume=float(row[5]),
                    quote_volume=float(row[7]),
                    trades=int(row[8]),
                    taker_buy_base_volume=float(row[9]),
                    taker_buy_quote_volume=float(row[10]),
                    is_closed=is_closed,
                )
            )
        dedup = {c.open_time_ms: c for c in candles}
        ordered = [dedup[k] for k in sorted(dedup.keys())][-limit:]
        if persist and ordered:
            await asyncio.to_thread(self.persist_candles, ordered)
        return ordered

    async def fetch_candles_paginated(
        self,
        symbol: str,
        timeframe: str = "H1",
        total_bars: int = 4500,
        *,
        exclude_unclosed: bool = True,
        client: httpx.AsyncClient | None = None,
        persist: bool = True,
    ) -> list[FuturesCandle]:
        """Fetch multi-month / multi-year closed Futures candles via backwards endTime pagination."""
        sym = symbol.upper()
        tf = timeframe.upper()
        interval = TF_BINANCE_MAP.get(tf)
        if not interval:
            raise ValueError(f"Unsupported Futures timeframe: {tf}")
        owns = client is None
        c = client or self._new_client()
        collected: dict[int, FuturesCandle] = {}
        end_time_ms: int | None = None
        now_ms = _now_ms()
        max_pages = max(1, (total_bars // 1400) + 2)
        try:
            for _ in range(max_pages):
                remaining = total_bars - len(collected)
                if remaining <= 0:
                    break
                params: dict[str, Any] = {
                    "symbol": sym,
                    "interval": interval,
                    "limit": min(1500, remaining + (1 if exclude_unclosed else 0)),
                }
                if end_time_ms is not None:
                    params["endTime"] = end_time_ms
                rows = await self._get_json("/fapi/v1/klines", params, client=c)
                if not isinstance(rows, list) or not rows:
                    break
                oldest_ot: int | None = None
                added = 0
                for row in rows:
                    ot = int(row[0])
                    ct = int(row[6])
                    oldest_ot = ot if oldest_ot is None else min(oldest_ot, ot)
                    is_closed = ct <= now_ms
                    if exclude_unclosed and not is_closed:
                        continue
                    if ot not in collected:
                        collected[ot] = FuturesCandle(
                            symbol=sym,
                            timeframe=tf,
                            open_time_ms=ot,
                            close_time_ms=ct,
                            timestamp_utc=datetime.fromtimestamp(ot / 1000, tz=UTC).isoformat(),
                            open=float(row[1]),
                            high=float(row[2]),
                            low=float(row[3]),
                            close=float(row[4]),
                            volume=float(row[5]),
                            quote_volume=float(row[7]),
                            trades=int(row[8]),
                            taker_buy_base_volume=float(row[9]),
                            taker_buy_quote_volume=float(row[10]),
                            is_closed=is_closed,
                        )
                        added += 1
                if oldest_ot is None or added == 0 or len(rows) < 50:
                    break
                end_time_ms = oldest_ot - 1
                await asyncio.sleep(0.08)
        finally:
            if owns:
                await c.aclose()
        ordered = [collected[k] for k in sorted(collected.keys())][-total_bars:]
        if persist and ordered:
            await asyncio.to_thread(self.persist_candles, ordered)
        return ordered

    async def fetch_funding_history_paginated(
        self,
        symbol: str,
        total_records: int = 1000,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> list[dict[str, Any]]:
        """Paginate historical 8h funding rates backwards and persist into DuckDB."""
        sym = symbol.upper()
        owns = client is None
        c = client or self._new_client()
        collected: dict[int, dict[str, Any]] = {}
        end_ms: int | None = None
        try:
            for _ in range(max(1, (total_records // 900) + 2)):
                if len(collected) >= total_records:
                    break
                params: dict[str, Any] = {"symbol": sym, "limit": min(1000, total_records - len(collected))}
                if end_ms is not None:
                    params["endTime"] = end_ms
                rows = await self._get_json("/fapi/v1/fundingRate", params, client=c)
                if not isinstance(rows, list) or not rows:
                    break
                oldest: int | None = None
                added = 0
                for r in rows:
                    ft = int(r.get("fundingTime") or 0)
                    if not ft:
                        continue
                    oldest = ft if oldest is None else min(oldest, ft)
                    if ft not in collected:
                        collected[ft] = r
                        added += 1
                if oldest is None or added == 0 or len(rows) < 50:
                    break
                end_ms = oldest - 1
        finally:
            if owns:
                await c.aclose()
        ordered = [collected[k] for k in sorted(collected.keys())][-total_records:]
        if ordered:
            await asyncio.to_thread(self.persist_funding_history, sym, ordered)
        return ordered

    async def archive_oi_history(
        self,
        symbol: str,
        *,
        period: str = "1h",
        limit: int = 500,
        client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        """Archive Binance Futures OI history (official REST retention cap: ~30 days)."""
        sym = symbol.upper()
        rows = await self._get_json(
            "/futures/data/openInterestHist",
            {"symbol": sym, "period": period, "limit": min(500, limit)},
            client=client,
        )
        out = rows if isinstance(rows, list) else []
        if out:
            await asyncio.to_thread(self.persist_oi_history, sym, period, out)
        return {
            "symbol": sym,
            "period": period,
            "archived_rows": len(out),
            "retention_note": "Binance /futures/data/openInterestHist retains ~30 days max; accumulate continuously into DuckDB for longer history.",
        }

    async def fetch_derivatives_raw(
        self,
        symbol: str,
        *,
        period: str = "15m",
        client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        sym = symbol.upper()
        owns = client is None
        c = client or self._new_client()
        try:
            res = await asyncio.gather(
                self._get_json("/fapi/v1/premiumIndex", {"symbol": sym}, client=c),
                self._get_json("/fapi/v1/openInterest", {"symbol": sym}, client=c),
                self._get_json("/futures/data/openInterestHist", {"symbol": sym, "period": period, "limit": 30}, client=c),
                self._get_json("/fapi/v1/fundingRate", {"symbol": sym, "limit": 40}, client=c),
                self._get_json("/futures/data/globalLongShortAccountRatio", {"symbol": sym, "period": period, "limit": 12}, client=c),
                self._get_json("/futures/data/topLongShortAccountRatio", {"symbol": sym, "period": period, "limit": 12}, client=c),
                self._get_json("/futures/data/topLongShortPositionRatio", {"symbol": sym, "period": period, "limit": 12}, client=c),
                self._get_json("/futures/data/takerlongshortRatio", {"symbol": sym, "period": period, "limit": 12}, client=c),
                self._get_json("/fapi/v1/aggTrades", {"symbol": sym, "limit": 100}, client=c),
                self._get_json("/fapi/v1/depth", {"symbol": sym, "limit": 20}, client=c),
                return_exceptions=True,
            )
            keys = (
                "premium_index", "open_interest", "oi_history", "funding_history",
                "global_ls", "top_account_ls", "top_position_ls", "taker_bs",
                "agg_trades", "orderbook",
            )
            out: dict[str, Any] = {}
            errors: dict[str, str] = {}
            for k, val in zip(keys, res, strict=True):
                if isinstance(val, Exception):
                    out[k] = None
                    errors[k] = str(val)[:160]
                else:
                    out[k] = val
            # Prefer fresh WS orderbook / mark price if available
            ws_ob = self.ws.fresh_orderbook(sym)
            if ws_ob is not None:
                out["orderbook"] = ws_ob
                out["orderbook_transport"] = "WS_LIVE"
            else:
                out["orderbook_transport"] = "REST_FALLBACK" if out["orderbook"] is not None else "UNAVAILABLE"
            ws_mp = self.ws.fresh_mark_price(sym)
            if ws_mp is not None:
                out["ws_mark_price"] = ws_mp
            out["liquidations"] = self.ws.recent_liquidations(sym, window_sec=3600.0)
            out["errors"] = errors
            # Persist OI & funding histories into DuckDB
            if isinstance(out["oi_history"], list):
                await asyncio.to_thread(self.persist_oi_history, sym, period, out["oi_history"])
            if isinstance(out["funding_history"], list):
                await asyncio.to_thread(self.persist_funding_history, sym, out["funding_history"])
            return out
        finally:
            if owns:
                await c.aclose()

    def load_cached_candles_duckdb(self, symbol: str, timeframe: str, limit: int = 1000) -> list[FuturesCandle]:
        if not self._ensure_duckdb() or self.duckdb is None:
            return []
        try:
            with duckdb.connect(str(self.duckdb.db_path), read_only=True) as conn:
                rows = conn.execute(
                    """
                    SELECT symbol, timeframe, open_time_ms, close_time_ms, timestamp_utc,
                           open, high, low, close, volume, quote_volume, trades,
                           taker_buy_base_volume, taker_buy_quote_volume, is_closed, provider
                    FROM cf_candles
                    WHERE symbol = ? AND timeframe = ? AND is_closed = TRUE
                    ORDER BY open_time_ms DESC
                    LIMIT ?
                    """,
                    [symbol.upper(), timeframe.upper(), limit],
                ).fetchall()
            rows.reverse()
            return [
                FuturesCandle(
                    symbol=r[0], timeframe=r[1], open_time_ms=int(r[2]), close_time_ms=int(r[3]),
                    timestamp_utc=r[4].replace(tzinfo=UTC).isoformat() if hasattr(r[4], "isoformat") else str(r[4]),
                    open=float(r[5]), high=float(r[6]), low=float(r[7]), close=float(r[8]),
                    volume=float(r[9]), quote_volume=float(r[10]), trades=int(r[11]),
                    taker_buy_base_volume=float(r[12]), taker_buy_quote_volume=float(r[13]),
                    is_closed=bool(r[14]), provider=str(r[15]),
                )
                for r in rows
            ]
        except Exception:
            return []

    def health(self) -> dict[str, Any]:
        return {
            "provider": PROVIDER_ID,
            "contract_type": CONTRACT_TYPE_TARGET,
            "quote_asset": QUOTE_ASSET_TARGET,
            "margin_asset": MARGIN_ASSET_TARGET,
            "eligible_contracts": len(self.universe),
            "excluded_contracts_summary": self.excluded_contracts_summary,
            "last_universe_refresh_utc": self.last_universe_refresh_utc,
            "last_reconcile_utc": self.last_reconcile_utc,
            "rest_requests_total": self.rest_requests_total,
            "rest_failures_total": self.rest_failures_total,
            "rate_limit": self.rate_guard.status_dict(),
            "websocket": self.ws.status(),
            "duckdb_ready": self._duck_ready,
            "supported_timeframes": list(TF_SECONDS_MAP.keys()),
        }
