"""M01 Market Data Engine Coordinator & Real-Time WebSocket Broadcaster."""

import asyncio
import time
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from app.market_data.dom_adapter import DOMAdapter
from app.market_data.models import (
    DataValidityStatus,
    InstrumentCategory,
    MarketDataMetrics,
    NormalizedCandle,
    NormalizedDOM,
    NormalizedSymbol,
    NormalizedTick,
)
from app.market_data.mt5_service import MT5Service
from app.market_data.normalizer import MarketDataNormalizer
from app.market_data.ohlc_engine import OHLCEngine
from app.market_data.symbol_discovery import SymbolDiscoveryService
from app.market_data.tick_engine import TickDataEngine
from app.market_data.validator import MarketDataValidator
from app.persistence.redis_store import (
    CHANNEL_TICK_STREAM,
    KEY_MARKET_HEALTH,
    KEY_MT5_STATUS,
    KEY_SYMBOLS_CATALOG,
    KEY_TICK_PREFIX,
    RedisStore,
)
from app.persistence.sqlite_store import SQLiteStore


class MarketDataEngine:
    """Centralized M01 Market Data Engine coordinating ingestion, validation, cache, and WS."""

    def __init__(
        self,
        mt5: MT5Service,
        redis: RedisStore,
        sqlite: SQLiteStore,
        stale_tick_threshold_sec: float = 10.0,
    ) -> None:
        self.mt5 = mt5
        self.redis = redis
        self.sqlite = sqlite
        self.normalizer = MarketDataNormalizer()
        self.validator = MarketDataValidator(stale_tick_threshold_sec=stale_tick_threshold_sec)
        self.symbols = SymbolDiscoveryService(mt5, self.normalizer, self.validator)
        self.ticks = TickDataEngine(mt5, self.normalizer, self.validator)
        self.ohlc = OHLCEngine(mt5, self.normalizer, self.validator)
        self.dom = DOMAdapter(mt5)
        self.metrics = MarketDataMetrics()
        self._subscribers: dict[int, tuple[set[str], asyncio.Queue[dict[str, Any]]]] = {}
        self._next_sub_id = 1
        self._stream_task: asyncio.Task[None] | None = None
        self._running = False

    async def start(self) -> None:
        """Start the M01 engine and background broadcaster."""
        self._running = True
        mt5_status = self.mt5.health_check()
        await self.redis.set_json(KEY_MT5_STATUS, mt5_status, ttl_seconds=60)
        if mt5_status.get("status") == "connected":
            discovered = self.symbols.discover_all(include_hidden=True)
            self.metrics.symbols_discovered = len(discovered)
            if discovered:
                await self.redis.set_json(
                    KEY_SYMBOLS_CATALOG,
                    [s.model_dump(mode="json") for s in discovered[:500]],
                    ttl_seconds=300,
                )
        self._stream_task = asyncio.create_task(self._broadcast_loop(), name="m01-ws-broadcaster")
        logger.info("M01 MarketDataEngine started.")

    async def shutdown(self) -> None:
        """Stop background tasks and release DOM & MT5 resources cleanly."""
        self._running = False
        if self._stream_task is not None:
            self._stream_task.cancel()
            try:
                await self._stream_task
            except asyncio.CancelledError:
                pass
            self._stream_task = None
        self.dom.release_all()
        self._subscribers.clear()
        logger.info("M01 MarketDataEngine shut down.")

    def register_subscriber(self, symbols: set[str]) -> tuple[int, asyncio.Queue[dict[str, Any]]]:
        """Register a bounded WebSocket subscriber queue."""
        sub_id = self._next_sub_id
        self._next_sub_id += 1
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
        self._subscribers[sub_id] = (symbols, queue)
        return sub_id, queue

    def unregister_subscriber(self, sub_id: int) -> None:
        self._subscribers.pop(sub_id, None)

    async def _broadcast_loop(self) -> None:
        """Controlled-frequency loop pushing latest ticks to active WS subscribers."""
        while self._running:
            try:
                if not self._subscribers:
                    await asyncio.sleep(0.5)
                    continue

                watched: set[str] = set()
                for syms, _ in self._subscribers.values():
                    watched.update(syms)

                for sym in watched:
                    tick = await self.fetch_latest_tick(sym)
                    if tick is None:
                        continue
                    event = {
                        "type": "tick",
                        "timestamp_utc": datetime.now(UTC).isoformat(),
                        "data": tick.model_dump(mode="json"),
                    }
                    for sub_syms, q in list(self._subscribers.values()):
                        if sym in sub_syms:
                            if q.full():
                                try:
                                    q.get_nowait()  # Drop oldest frame to prevent memory bloat
                                except asyncio.QueueEmpty:
                                    pass
                            try:
                                q.put_nowait(event)
                            except asyncio.QueueFull:
                                pass

                await asyncio.sleep(0.5)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("M01 broadcast loop error: {}", exc)
                await asyncio.sleep(1.0)

    async def discover_symbols(
        self,
        include_hidden: bool = True,
        category: InstrumentCategory | None = None,
        search: str | None = None,
        refresh: bool = False,
    ) -> list[NormalizedSymbol]:
        """Discover and filter broker symbols, updating metrics and Redis cache."""
        start = time.perf_counter()
        if refresh or self.symbols.cached_count == 0:
            discovered = self.symbols.discover_all(include_hidden=include_hidden)
            self.metrics.symbols_discovered = len(discovered)
            if discovered:
                await self.redis.set_json(
                    KEY_SYMBOLS_CATALOG,
                    [s.model_dump(mode="json") for s in discovered[:500]],
                    ttl_seconds=300,
                )
        self.metrics.last_processing_latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return self.symbols.filter_symbols(
            category=category,
            visible_only=not include_hidden,
            search=search,
        )

    async def fetch_latest_tick(self, broker_symbol: str) -> NormalizedTick | None:
        """Fetch, validate, cache, and publish the latest tick for a symbol."""
        start = time.perf_counter()
        tick = self.ticks.get_latest_tick(broker_symbol)
        self.metrics.last_processing_latency_ms = round((time.perf_counter() - start) * 1000, 2)

        if tick is None:
            return None

        self.metrics.ticks_received += 1
        if tick.validity_status == DataValidityStatus.VALID:
            self.metrics.ticks_accepted += 1
            payload = tick.model_dump(mode="json")
            await self.redis.set_json(f"{KEY_TICK_PREFIX}{broker_symbol}", payload, ttl_seconds=60)
            await self.redis.publish_event(CHANNEL_TICK_STREAM, payload)
        else:
            self.metrics.ticks_rejected += 1
            if tick.validity_status == DataValidityStatus.STALE:
                self.metrics.stale_ticks += 1
            elif tick.validity_status == DataValidityStatus.DUPLICATE:
                self.metrics.duplicate_ticks += 1
            self.sqlite.record_rejected(
                record_type="TICK",
                broker_symbol=broker_symbol,
                validity_status=tick.validity_status.value,
                reasons=tick.rejection_reasons,
                payload=tick.model_dump(mode="json"),
            )
        return tick

    def fetch_historical_ticks(
        self,
        broker_symbol: str,
        date_from: datetime,
        date_to: datetime | None = None,
        count: int = 1000,
    ) -> tuple[list[NormalizedTick], list[NormalizedTick]]:
        """Retrieve and validate historical ticks."""
        start = time.perf_counter()
        valid, rejected = self.ticks.get_historical_ticks(
            broker_symbol=broker_symbol,
            date_from=date_from,
            date_to=date_to,
            count=count,
        )
        self.metrics.ticks_received += len(valid) + len(rejected)
        self.metrics.ticks_accepted += len(valid)
        self.metrics.ticks_rejected += len(rejected)
        self.metrics.last_processing_latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return valid, rejected

    def fetch_candles(
        self,
        broker_symbol: str,
        timeframe: str,
        count: int = 200,
        start_pos: int = 0,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> dict[str, Any]:
        """Retrieve, validate, and checkpoint historical OHLC candles."""
        start = time.perf_counter()
        if date_from is not None and date_to is not None:
            res = self.ohlc.get_candles_by_range(broker_symbol, timeframe, date_from, date_to)
        else:
            res = self.ohlc.get_candles_by_count(
                broker_symbol, timeframe, count=count, start_pos=start_pos
            )

        valid: list[NormalizedCandle] = res.get("valid_candles", [])
        rejected: list[NormalizedCandle] = res.get("rejected_candles", [])
        gaps: list[dict[str, Any]] = res.get("gaps", [])

        self.metrics.candles_processed += len(valid) + len(rejected)
        self.metrics.candles_rejected += len(rejected)
        self.metrics.gaps_detected += len(gaps)
        self.metrics.last_processing_latency_ms = round((time.perf_counter() - start) * 1000, 2)

        if valid:
            self.sqlite.upsert_checkpoint(
                broker_symbol=broker_symbol,
                timeframe=timeframe.upper(),
                last_timestamp_utc=valid[-1].timestamp_utc.isoformat(),
                records_count=len(valid),
            )
        for bad in rejected[:10]:
            self.sqlite.record_rejected(
                record_type="CANDLE",
                broker_symbol=broker_symbol,
                validity_status=bad.validity_status.value,
                reasons=bad.rejection_reasons,
                payload=bad.model_dump(mode="json"),
            )
        return res

    def fetch_dom(self, broker_symbol: str) -> NormalizedDOM:
        """Retrieve broker Market Depth snapshot or explicit UNAVAILABLE status."""
        return self.dom.get_snapshot(broker_symbol)

    async def get_data_health(self) -> dict[str, Any]:
        """Aggregate M01 health, metrics, Redis cache, and SQLite buffer status."""
        mt5_health = self.mt5.health_check()
        if mt5_health.get("status") not in {"connected", "terminal_open_no_session"}:
            self.metrics.connection_failures += 1

        payload = {
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "mt5": mt5_health,
            "metrics": self.metrics.model_dump(mode="json"),
            "redis": await self.redis.health_check(),
            "sqlite": self.sqlite.health_check(),
            "active_ws_subscribers": len(self._subscribers),
        }
        await self.redis.set_json(KEY_MARKET_HEALTH, payload, ttl_seconds=30)
        return payload
