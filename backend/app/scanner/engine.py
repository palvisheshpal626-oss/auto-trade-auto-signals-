"""M02 Multi-Market Scanner Engine Coordinator & Background Scheduler."""

import asyncio
import time
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from app.market_data.engine import MarketDataEngine
from app.market_data.models import (
    SUPPORTED_TIMEFRAMES,
    DataValidityStatus,
    InstrumentCategory,
    NormalizedSymbol,
    NormalizedTick,
)
from app.persistence.redis_store import (
    CHANNEL_SCANNER_EVENTS,
    KEY_SCANNER_OVERVIEW,
    KEY_SCANNER_RANKED,
    KEY_SCANNER_STATUS,
    RedisStore,
)
from app.persistence.sqlite_store import SQLiteStore
from app.scanner.filters import MarketConditionFilter
from app.scanner.models import (
    RankingWeights,
    ScannerCycleMetrics,
    ScannerFilterConfig,
    ScannerOverview,
    ScannerSnapshot,
    ScannerStatus,
    TimeframeAvailability,
)
from app.scanner.ranking import ScannerRankingEngine
from app.scanner.persistence import M02PersistenceStore
from app.scanner.multi_provider_runner import MultiProviderM02Runner
from app.scanner.registry import ScannerSymbolRegistry
from app.scanner.watchlist_manager import WatchlistManager


class MultiMarketScannerEngine:
    """Asynchronous M02 multi-provider scanner & intelligence coordinator."""

    def __init__(
        self,
        market_data: MarketDataEngine,
        redis: RedisStore,
        sqlite: SQLiteStore,
        filter_config: ScannerFilterConfig | None = None,
        ranking_weights: RankingWeights | None = None,
    ) -> None:
        self.market_data = market_data
        self.redis = redis
        self.sqlite = sqlite
        self.filter_config = filter_config or ScannerFilterConfig()
        self.registry = ScannerSymbolRegistry(market_data.symbols)
        self.condition_filter = MarketConditionFilter(self.filter_config)
        self.ranker = ScannerRankingEngine(ranking_weights, self.filter_config)
        self.watchlists = WatchlistManager(sqlite)
        self.persistence = M02PersistenceStore(sqlite)
        self.multi_runner = MultiProviderM02Runner(self, self.persistence)

        # External intelligence engines attached during ServiceContainer.startup()
        self.data_intelligence: Any = None
        self.chart_ta: Any = None
        self.smc: Any = None
        self.pattern_scanner: Any = None
        self.signal_engine: Any = None
        self.news_macro: Any = None
        self.strategies: Any = None

        self.metrics = ScannerCycleMetrics()
        self._snapshots: dict[str, ScannerSnapshot] = {}
        self._multi_snapshots: dict[str, ScannerSnapshot] = {}
        self._ranked: list[ScannerSnapshot] = []
        self._previous_statuses: dict[str, ScannerStatus] = {}
        self._previous_sessions: dict[str, str] = {}
        self._previous_top_order: list[str] = []
        self._universe_cursor: int = 0
        self._unique_scanned_symbols: set[str] = set()
        self._total_discovered_count: int = 0
        self._scan_history: list[dict[str, Any]] = []

        self._subscribers: dict[int, asyncio.Queue[dict[str, Any]]] = {}
        self._next_sub_id = 1
        self._scheduler_task: asyncio.Task[None] | None = None
        self._multi_task: asyncio.Task[None] | None = None
        self._scan_lock = asyncio.Lock()
        self._multi_lock = asyncio.Lock()
        self._provider_locks: dict[str, asyncio.Lock] = {}
        self._running = False

    def attach_engines(
        self,
        *,
        data_intelligence: Any = None,
        chart_ta: Any = None,
        smc: Any = None,
        pattern_scanner: Any = None,
        signal_engine: Any = None,
        news_macro: Any = None,
        strategies: Any = None,
    ) -> None:
        self.data_intelligence = data_intelligence or self.data_intelligence
        self.chart_ta = chart_ta or self.chart_ta
        self.smc = smc or self.smc
        self.pattern_scanner = pattern_scanner or self.pattern_scanner
        self.signal_engine = signal_engine or self.signal_engine
        self.news_macro = news_macro or self.news_macro
        self.strategies = strategies or self.strategies

    def _register_multi_snapshot(self, snap: ScannerSnapshot) -> None:
        key = f"{snap.provider}:{snap.broker_symbol}"
        self._multi_snapshots[key] = snap
        self._snapshots[snap.broker_symbol] = snap
        self._unique_scanned_symbols.add(key)

    def _hydrate_persisted_state(self) -> None:
        self.persistence.ensure_schema()
        try:
            rows = self.persistence.list_symbol_analyses(limit=500)
            for r in rows:
                snap_raw = r.get("snapshot") or {}
                if snap_raw:
                    try:
                        snap = ScannerSnapshot.model_validate(snap_raw)
                        self._register_multi_snapshot(snap)
                    except Exception:
                        continue
            cycles = self.persistence.get_recent_cycles(limit=30)
            if cycles:
                self._scan_history = list(reversed(cycles))
                rollups = self.persistence.get_provider_rollups_from_db()
                self.metrics.ta_analyzed_count = sum(int(x.get("persisted_ta_ok") or 0) for x in rollups)
                self.metrics.mtf_analyzed_count = sum(int(x.get("persisted_mtf_ok") or 0) for x in rollups)
                self.metrics.patterns_detected_count = sum(int(x.get("patterns_persisted") or 0) for x in rollups)
                self.metrics.signals_generated_count = sum(int(x.get("signals_persisted_total") or 0) for x in rollups)
                self.metrics.signals_rejected_count = sum(int(x.get("signals_persisted_rejected") or 0) for x in rollups)
                self.metrics.ranked_opportunities_count = sum(int(x.get("opportunity_count") or 0) for x in rollups)
                self.metrics.analysis_completed_count = self.metrics.ta_analyzed_count
        except Exception as exc:
            logger.debug("M02 hydrate persisted state warning: {}", exc)

    async def start(self) -> None:
        """Start WatchlistManager and the controlled background scanner loop."""
        if self._running:
            return
        self.watchlists.initialize()
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS m02_scanner_state (id INTEGER PRIMARY KEY CHECK (id = 1), universe_cursor INTEGER NOT NULL, batch_number INTEGER NOT NULL, updated_at_utc TEXT NOT NULL);"
                )
            conn = self.sqlite._connect()
            row = conn.execute("SELECT universe_cursor, batch_number FROM m02_scanner_state WHERE id = 1;").fetchone()
            conn.close()
            if row:
                self._universe_cursor = int(row["universe_cursor"] or 0)
                self.metrics.batch_number = int(row["batch_number"] or 0)
                self.metrics.universe_cursor = self._universe_cursor
        except Exception:
            pass
        self._hydrate_persisted_state()
        self._running = True
        self.metrics.scheduler_running = True
        self._scheduler_task = asyncio.create_task(
            self._scheduler_loop(), name="m02-scanner-scheduler"
        )
        self._multi_task = asyncio.create_task(
            self._multi_provider_loop(), name="m02-multi-provider-intel"
        )
        logger.info("M02 MultiMarketScannerEngine started (multi-provider intelligence enabled).")

    async def shutdown(self) -> None:
        """Stop background scheduler cleanly without leaking tasks."""
        self._running = False
        self.metrics.scheduler_running = False
        for t in (self._scheduler_task, self._multi_task):
            if t is not None:
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass
        self._scheduler_task = None
        self._multi_task = None
        self._subscribers.clear()
        logger.info("M02 MultiMarketScannerEngine shut down.")

    def register_subscriber(self) -> tuple[int, asyncio.Queue[dict[str, Any]]]:
        sub_id = self._next_sub_id
        self._next_sub_id += 1
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
        self._subscribers[sub_id] = q
        return sub_id, q

    def unregister_subscriber(self, sub_id: int) -> None:
        self._subscribers.pop(sub_id, None)

    def _emit_event(self, event_type: str, payload: dict[str, Any]) -> None:
        """Push bounded scanner event to WebSocket subscribers (non-blocking)."""
        if not self._subscribers:
            return
        event = {
            "type": event_type,
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "data": payload,
        }
        for q in list(self._subscribers.values()):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    async def _scheduler_loop(self) -> None:
        while self._running:
            try:
                await self.run_scan_cycle(refresh_registry=(self.metrics.cycle_count % 15 == 0))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.metrics.last_error = str(exc)
                logger.warning("M02 scan cycle error: {}", exc)
            await asyncio.sleep(self.filter_config.scan_interval_sec)

    async def _multi_provider_loop(self) -> None:
        """Periodic multi-provider analysis cycle (Binance Spot/Futures + Forex + MT5)."""
        await asyncio.sleep(45.0)
        while self._running:
            try:
                await self.run_multi_provider_analysis(max_per_provider=4)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.metrics.last_error = str(exc)[:180]
                logger.warning("M02 multi-provider cycle error: {}", exc)
            await asyncio.sleep(300.0)

    def _get_provider_lock(self, key: str) -> asyncio.Lock:
        lock = self._provider_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._provider_locks[key] = lock
        return lock

    async def run_multi_provider_analysis(
        self,
        *,
        providers: list[str] | None = None,
        category_filter: str | None = None,
        timeframes: tuple[str, ...] = ("M15", "H1", "H4", "D1"),
        max_per_provider: int = 10,
        symbols_override: list[str] | None = None,
    ) -> dict[str, Any]:
        """Execute full discovery -> tick -> candle -> TA -> MTF -> patterns -> signals -> ranking."""
        lock_key = ",".join(sorted(providers)) if providers else (category_filter or "ALL").upper()
        lock = self._get_provider_lock(lock_key)
        async with lock:
            res = await self.multi_runner.run_providers_cycle(
                providers=providers,
                category_filter=category_filter,
                timeframes=timeframes,
                max_per_provider=max_per_provider,
                symbols_override=symbols_override,
            )
            rollups = self.persistence.get_provider_rollups_from_db()
            self.metrics.ta_analyzed_count = sum(int(x.get("persisted_ta_ok") or 0) for x in rollups)
            self.metrics.mtf_analyzed_count = sum(int(x.get("persisted_mtf_ok") or 0) for x in rollups)
            self.metrics.patterns_detected_count = sum(int(x.get("patterns_persisted") or 0) for x in rollups)
            self.metrics.signals_generated_count = sum(int(x.get("signals_persisted_total") or 0) for x in rollups)
            self.metrics.signals_rejected_count = sum(int(x.get("signals_persisted_rejected") or 0) for x in rollups)
            self.metrics.ranked_opportunities_count = sum(int(x.get("opportunity_count") or 0) for x in rollups)
            self.metrics.analysis_completed_count = self.metrics.ta_analyzed_count
            self._emit_event(
                "scanner_cycle_completed",
                {
                    "mode": "multi_provider_analysis",
                    "cycles": [c.get("scan_id") for c in res.get("cycles", [])],
                    "ta_analyzed": self.metrics.ta_analyzed_count,
                    "patterns": self.metrics.patterns_detected_count,
                },
            )
            return res

    async def run_scan_cycle(
        self,
        refresh_registry: bool = True,
        preloaded_ticks: dict[str, NormalizedTick] | None = None,
        now_utc: datetime | None = None,
    ) -> list[ScannerSnapshot]:
        """Execute one complete scan -> filter -> rank -> publish cycle."""
        async with self._scan_lock:
            cycle_start = datetime.now(UTC)
            t0 = time.perf_counter()
            self.metrics.last_cycle_start_utc = cycle_start

            symbols: list[NormalizedSymbol]
            if refresh_registry or not self.registry.all_symbols():
                symbols = await asyncio.to_thread(self.registry.sync, include_hidden=True)
            else:
                symbols = self.registry.all_symbols()

            self._total_discovered_count = len(symbols)
            pinned_set = self.watchlists.all_pinned_symbols()
            if preloaded_ticks is None and len(symbols) > self.filter_config.max_symbols_per_scan:
                limit = max(self.filter_config.max_symbols_per_scan, 350)
                pinned_syms = [s for s in symbols if s.broker_symbol in pinned_set]
                forex_visible = [
                    s
                    for s in symbols
                    if s.category.value == "FOREX"
                    and s.visible
                    and s.broker_symbol not in pinned_set
                ][:60]
                priority_set = {s.broker_symbol for s in pinned_syms} | {
                    s.broker_symbol for s in forex_visible
                }
                rotating_pool = [s for s in symbols if s.broker_symbol not in priority_set]
                rot_slots = max(1, limit - len(priority_set))
                if rotating_pool:
                    start = self._universe_cursor % len(rotating_pool)
                    doubled = rotating_pool + rotating_pool
                    rot_batch = doubled[start : start + rot_slots]
                    self._universe_cursor = (start + len(rot_batch)) % len(rotating_pool)
                else:
                    rot_batch = []

                seen_syms: set[str] = set()
                balanced: list[Any] = []
                for s in pinned_syms + forex_visible + rot_batch:
                    if s.broker_symbol not in seen_syms:
                        seen_syms.add(s.broker_symbol)
                        balanced.append(s)
                    if len(balanced) >= limit:
                        break
                symbols = balanced or symbols[:limit]

            now = now_utc or datetime.now(UTC)

            raw_snapshots: list[ScannerSnapshot] = []
            failed_count = 0
            rejected_count = 0
            updates_count = 0
            data_ok_count = 0
            data_failed_count = 0
            hist_ok_count = 0
            unsupported_count = 0
            failure_reasons: dict[str, int] = {}
            import uuid as _uuid

            scan_id = f"m02-{_uuid.uuid4().hex[:8]}"

            # Separate ingestion: pull ticks from M01 (or preloaded batch in tests/benchmarks)
            ticks_by_symbol: dict[str, NormalizedTick | None] = {}
            if preloaded_ticks is not None:
                for s in symbols:
                    ticks_by_symbol[s.broker_symbol] = preloaded_ticks.get(s.broker_symbol)
            else:
                for idx, s in enumerate(symbols):
                    ticks_by_symbol[s.broker_symbol] = self.market_data.ticks.get_latest_tick(
                        s.broker_symbol, auto_select=False
                    )
                    if idx % 25 == 24:
                        await asyncio.sleep(0)

            for s in symbols:
                try:
                    tick = ticks_by_symbol.get(s.broker_symbol)
                    if tick is not None:
                        updates_count += 1
                        if tick.validity_status == DataValidityStatus.VALID:
                            data_ok_count += 1
                        else:
                            data_failed_count += 1
                    else:
                        data_failed_count += 1
                    eval_res = self.condition_filter.evaluate(s, tick, now_utc=now)
                    status: ScannerStatus = eval_res["scanner_status"]  # type: ignore[assignment]
                    is_tradable: bool = bool(eval_res["is_tradable"])
                    if not is_tradable:
                        rejected_count += 1
                        for rsn in list(eval_res["rejection_reasons"]):  # type: ignore[arg-type]
                            failure_reasons[str(rsn)] = failure_reasons.get(str(rsn), 0) + 1
                    if status == ScannerStatus.UNTRADEABLE:
                        unsupported_count += 1

                    # Reuse M01 SQLite checkpoints for timeframe availability
                    cp = self.sqlite.get_checkpoint(s.broker_symbol, "M15")
                    if cp is not None:
                        hist_ok_count += 1
                    latest_candle_dt = (
                        datetime.fromisoformat(cp["last_timestamp_utc"]) if cp else None
                    )

                    snap = ScannerSnapshot(
                        broker_symbol=s.broker_symbol,
                        internal_symbol=s.internal_symbol,
                        category=s.category,
                        sub_category=self.registry.get_sub_category(s.broker_symbol),
                        bid=tick.bid if tick else s.bid,
                        ask=tick.ask if tick else s.ask,
                        mid_price=tick.mid_price if tick else None,
                        spread=tick.spread if tick else None,
                        spread_points=eval_res["spread_points"],  # type: ignore[arg-type]
                        spread_baseline_points=eval_res["spread_baseline_points"],  # type: ignore[arg-type]
                        spread_condition=str(eval_res["spread_condition"]),
                        price_movement_pct=float(eval_res["price_movement_pct"]),  # type: ignore[arg-type]
                        volatility_pct=float(eval_res["volatility_pct"]),  # type: ignore[arg-type]
                        tick_updates_count=int(eval_res["tick_updates_count"]),  # type: ignore[arg-type]
                        last_tick_utc=tick.broker_timestamp_utc if tick else None,
                        local_receipt_utc=tick.local_receipt_utc if tick else None,
                        freshness_seconds=eval_res["freshness_seconds"],  # type: ignore[arg-type]
                        market_session=str(eval_res["market_session"]),
                        broker_trade_allowed=(s.trade_mode != 0),
                        data_quality_status=(
                            tick.validity_status if tick else DataValidityStatus.UNAVAILABLE
                        ),
                        latest_candle_utc=latest_candle_dt,
                        available_timeframes=1 if cp else 0,
                        scanner_status=status,
                        is_tradable=is_tradable,
                        rejection_reasons=list(eval_res["rejection_reasons"]),  # type: ignore[arg-type]
                        pinned=(s.broker_symbol in pinned_set),
                        provider="mt5_broker_terminal",
                        market="MT5_BROKER",
                    )
                    raw_snapshots.append(snap)
                    self._detect_and_emit_transitions(snap)
                except Exception as exc:
                    failed_count += 1
                    rk = f"EXCEPTION:{type(exc).__name__}"
                    failure_reasons[rk] = failure_reasons.get(rk, 0) + 1
                    logger.debug("Scanner failed on {}: {}", s.broker_symbol, exc)

            t_rank_start = time.perf_counter()
            ranked = self.ranker.rank(raw_snapshots)
            ranking_ms = round((time.perf_counter() - t_rank_start) * 1000, 2)

            self._ranked = ranked
            for s in ranked:
                self._snapshots[s.broker_symbol] = s
                self._unique_scanned_symbols.add(s.broker_symbol)
            if len(self._snapshots) > 1500:
                keep_keys = list(self._snapshots.keys())[-1500:]
                self._snapshots = {k: self._snapshots[k] for k in keep_keys}

            top_order = [s.broker_symbol for s in ranked[:20]]
            if top_order != self._previous_top_order:
                self._emit_event("watchlist_ranking_changed", {"top_symbols": top_order})
                self._previous_top_order = top_order

            total_ms = round((time.perf_counter() - t0) * 1000, 2)
            self.metrics.cycle_count += 1
            self.metrics.last_cycle_end_utc = datetime.now(UTC)
            self.metrics.last_scan_duration_ms = total_ms
            self.metrics.last_ranking_duration_ms = ranking_ms
            self.metrics.symbols_processed = len(ranked)
            self.metrics.symbols_failed = failed_count
            self.metrics.symbols_rejected = rejected_count
            self.metrics.data_updates_processed += updates_count
            self.metrics.last_error = None
            self.metrics.batch_number = self.metrics.cycle_count
            self.metrics.batch_size = len(ranked)
            self.metrics.unique_scanned_count = len(self._unique_scanned_symbols)
            self.metrics.universe_cursor = self._universe_cursor
            self.metrics.last_scan_id = scan_id
            self.metrics.selected_count = len(symbols)
            self.metrics.data_ok_count = data_ok_count
            self.metrics.data_failed_count = data_failed_count
            self.metrics.historical_available_count = hist_ok_count
            # Keep analysis_completed_count synchronized with persisted multi-provider TA counts
            # (zero when run standalone without multi-provider analysis!)
            if self._multi_snapshots:
                self.metrics.analysis_completed_count = sum(
                    1 for s in self._multi_snapshots.values() if s.indicator_status == "COMPLETED"
                )
            else:
                self.metrics.analysis_completed_count = 0
            self.metrics.unsupported_count = unsupported_count
            self.metrics.failure_reasons = failure_reasons
            total_univ = self._total_discovered_count or len(self.registry.all_symbols())
            self.metrics.remaining_in_universe = max(0, total_univ - len(self._unique_scanned_symbols))
            tick_cycle_rec = {
                "scan_id": scan_id,
                "provider_id": "mt5_broker_terminal_ticks",
                "market_category": "MT5_TICK_SWEEP",
                "started_at_utc": cycle_start.isoformat(),
                "completed_at_utc": self.metrics.last_cycle_end_utc.isoformat(),
                "duration_ms": total_ms,
                "discovered_count": total_univ,
                "selected_count": len(symbols),
                "scanned_count": len(ranked),
                "tick_ok_count": data_ok_count,
                "tick_failed_count": data_failed_count,
                "historical_ok_count": hist_ok_count,
                "ta_analyzed_count": 0,
                "mtf_analyzed_count": 0,
                "patterns_detected_count": 0,
                "signals_generated_count": 0,
                "signals_rejected_count": 0,
                "ranked_opportunities_count": 0,
                "stale_count": sum(1 for r in ranked if r.scanner_status == ScannerStatus.STALE),
                "market_closed_count": sum(1 for r in ranked if r.scanner_status == ScannerStatus.MARKET_CLOSED),
                "timeframes": ["M15"] if hist_ok_count else [],
                "failure_reasons": dict(sorted(failure_reasons.items(), key=lambda kv: kv[1], reverse=True)[:10]),
                "error": None,
            }
            if preloaded_ticks is None:
                self.persistence.record_cycle(tick_cycle_rec)
            self._scan_history.append(
                {
                    "scan_id": scan_id,
                    "start_utc": cycle_start.isoformat(),
                    "end_utc": self.metrics.last_cycle_end_utc.isoformat(),
                    "discovered": total_univ,
                    "selected": len(symbols),
                    "actually_scanned": len(ranked),
                    "data_ok": data_ok_count,
                    "data_failed": data_failed_count,
                    "historical_available": hist_ok_count,
                    "stale": tick_cycle_rec["stale_count"],
                    "market_closed": tick_cycle_rec["market_closed_count"],
                    "rejected": rejected_count,
                    "analysis_completed": 0,
                    "duration_ms": total_ms,
                    "top_failure_reasons": dict(sorted(failure_reasons.items(), key=lambda kv: kv[1], reverse=True)[:5]),
                }
            )
            if len(self._scan_history) > 30:
                self._scan_history = self._scan_history[-30:]
            try:
                with self.sqlite.transaction() as conn:
                    conn.execute(
                        "INSERT INTO m02_scanner_state (id, universe_cursor, batch_number, updated_at_utc) VALUES (1, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET universe_cursor = excluded.universe_cursor, batch_number = excluded.batch_number, updated_at_utc = excluded.updated_at_utc;",
                        (self._universe_cursor, self.metrics.batch_number, datetime.now(UTC).isoformat()),
                    )
            except Exception:
                pass

            self._emit_event(
                "scanner_cycle_completed",
                {
                    "cycle": self.metrics.cycle_count,
                    "symbols_processed": len(ranked),
                    "duration_ms": total_ms,
                },
            )

            # Publish hot state to Redis (non-blocking if Redis offline)
            overview = self.get_overview()
            await self.redis.set_json(
                KEY_SCANNER_STATUS, self.metrics.model_dump(mode="json"), ttl_seconds=60
            )
            await self.redis.set_json(
                KEY_SCANNER_OVERVIEW, overview.model_dump(mode="json"), ttl_seconds=60
            )
            await self.redis.set_json(
                KEY_SCANNER_RANKED,
                [s.model_dump(mode="json") for s in ranked[:250]],
                ttl_seconds=60,
            )
            await self.redis.publish_event(
                CHANNEL_SCANNER_EVENTS,
                {"type": "scanner_cycle_completed", "cycle": self.metrics.cycle_count},
            )

            return ranked

    def _detect_and_emit_transitions(self, snap: ScannerSnapshot) -> None:
        sym = snap.broker_symbol
        prev_status = self._previous_statuses.get(sym)
        prev_session = self._previous_sessions.get(sym)

        if prev_status != snap.scanner_status:
            self._previous_statuses[sym] = snap.scanner_status
            if snap.scanner_status == ScannerStatus.STALE:
                self._emit_event("symbol_became_stale", {"symbol": sym})
            elif snap.scanner_status == ScannerStatus.WIDE_SPREAD:
                self._emit_event(
                    "spread_exceeded",
                    {"symbol": sym, "spread_points": snap.spread_points},
                )
            elif not snap.is_tradable:
                self._emit_event(
                    "symbol_untradeable",
                    {"symbol": sym, "status": snap.scanner_status.value},
                )
            else:
                self._emit_event(
                    "symbol_state_updated",
                    {"symbol": sym, "status": snap.scanner_status.value},
                )

        if prev_session is not None and prev_session != snap.market_session:
            self._emit_event(
                "market_session_changed",
                {"symbol": sym, "from": prev_session, "to": snap.market_session},
            )
        self._previous_sessions[sym] = snap.market_session

    def _combined_snapshots(self) -> list[ScannerSnapshot]:
        """Return multi-provider analyzed snapshots merged with MT5 tick snapshots without mixing providers."""
        merged: dict[str, ScannerSnapshot] = {}
        for s in self._ranked:
            merged[f"{s.provider}:{s.broker_symbol}"] = s
        for key, s in self._multi_snapshots.items():
            merged[key] = s
        items = list(merged.values())
        items.sort(key=lambda s: (s.indicator_status == "COMPLETED", s.ranking_score), reverse=True)
        for idx, it in enumerate(items, start=1):
            if it.rank == 0:
                it.rank = idx
        return items

    def get_overview(self) -> ScannerOverview:
        items = self._combined_snapshots()
        mt5_items = self._ranked
        rollups = self.persistence.get_provider_rollups_from_db()
        total_disc = len(self.registry.all_symbols())
        mm = getattr(self.data_intelligence, "multi_market", None) if self.data_intelligence is not None else None
        if mm is not None:
            total_disc += (
                len(mm.instruments.get("CRYPTO_SPOT") or [])
                + len(mm.instruments.get("CRYPTO_FUTURES") or [])
                + len(mm.instruments.get("FOREX_BIQUOTE") or [])
            )
        ta_done = sum(int(x.get("persisted_ta_ok") or 0) for x in rollups)
        mtf_done = sum(int(x.get("persisted_mtf_ok") or 0) for x in rollups)
        pats_done = sum(int(x.get("patterns_persisted") or 0) for x in rollups)
        sigs_total = sum(int(x.get("signals_persisted_total") or 0) for x in rollups)
        sigs_rej = sum(int(x.get("signals_persisted_rejected") or 0) for x in rollups)
        opps_total = sum(int(x.get("opportunity_count") or 0) for x in rollups)
        return ScannerOverview(
            total_discovered=total_disc or len(self.registry.all_symbols()),
            total_scanned=len(items),
            active_forex=sum(
                1
                for s in items
                if s.category == InstrumentCategory.FOREX
                and s.scanner_status in {ScannerStatus.ACTIVE, ScannerStatus.WATCH}
            ),
            active_crypto=sum(
                1
                for s in items
                if s.category == InstrumentCategory.CRYPTO
                and (s.data_state == "LIVE" or s.scanner_status in {ScannerStatus.ACTIVE, ScannerStatus.WATCH})
            ),
            stale_count=sum(1 for s in items if s.scanner_status == ScannerStatus.STALE or s.data_state == "STALE"),
            wide_spread_count=sum(
                1 for s in items if s.scanner_status == ScannerStatus.WIDE_SPREAD
            ),
            market_closed_count=sum(
                1 for s in items if s.scanner_status == ScannerStatus.MARKET_CLOSED or s.data_state == "MARKET_CLOSED"
            ),
            untradeable_count=sum(1 for s in items if not s.is_tradable),
            latest_scan_duration_ms=self.metrics.last_scan_duration_ms,
            scheduler_running=self.metrics.scheduler_running,
            timestamp_utc=datetime.now(UTC),
            batch_number=self.metrics.batch_number,
            batch_size=len(mt5_items),
            unique_scanned_count=len(self._unique_scanned_symbols),
            remaining_in_universe=max(0, (total_disc or 0) - len(self._unique_scanned_symbols)),
            universe_cursor=self.metrics.universe_cursor,
            tradable_count=sum(1 for s in items if s.is_tradable),
            last_scan_id=self.metrics.last_scan_id,
            selected_count=self.metrics.selected_count,
            data_ok_count=sum(1 for s in items if s.data_state == "LIVE") or self.metrics.data_ok_count,
            data_failed_count=self.metrics.data_failed_count,
            historical_available_count=sum(1 for s in items if s.candle_count > 0) or self.metrics.historical_available_count,
            analysis_completed_count=ta_done,
            ta_analyzed_count=ta_done,
            mtf_analyzed_count=mtf_done,
            patterns_detected_count=pats_done,
            signals_generated_count=sigs_total,
            signals_rejected_count=sigs_rej,
            ranked_opportunities_count=opps_total,
            unsupported_count=self.metrics.unsupported_count,
            failure_reasons=dict(self.metrics.failure_reasons),
            coverage_funnel={
                "discovered": total_disc or len(self.registry.all_symbols()),
                "selected_batch": self.metrics.selected_count or len(items),
                "scanned_batch": len(items),
                "tick_data_ok": sum(1 for s in items if s.data_state == "LIVE") or self.metrics.data_ok_count,
                "tick_data_failed": self.metrics.data_failed_count,
                "historical_available": sum(1 for s in items if s.candle_count > 0) or self.metrics.historical_available_count,
                "tradable": sum(1 for s in items if s.is_tradable),
                "session_eligible": sum(1 for s in items if s.is_tradable and s.scanner_status != ScannerStatus.MARKET_CLOSED),
                "data_eligible": sum(1 for s in items if s.data_state == "LIVE" or s.scanner_status in {ScannerStatus.ACTIVE, ScannerStatus.WATCH}),
                "analyzed": ta_done,
                "mtf_analyzed": mtf_done,
                "patterns_detected": pats_done,
                "signals_generated": sigs_total,
                "ranked_opportunities": opps_total,
            },
            provider_summaries=rollups,
        )

    def query_snapshots(
        self,
        category: InstrumentCategory | None = None,
        status: ScannerStatus | None = None,
        min_spread: float | None = None,
        max_spread: float | None = None,
        max_freshness: float | None = None,
        min_volatility: float | None = None,
        search: str | None = None,
        watchlist_id: str | None = None,
        sort_by: str = "rank",
        limit: int = 200,
        offset: int = 0,
        provider: str | None = None,
        market: str | None = None,
        data_state: str | None = None,
    ) -> tuple[int, list[ScannerSnapshot]]:
        """Filter and sort multi-provider scanned instruments."""
        items = self._combined_snapshots()

        if watchlist_id:
            wl = self.watchlists.get(watchlist_id)
            if wl is not None:
                if wl.category_filter is not None:
                    items = [s for s in items if s.category == wl.category_filter]
                elif wl.symbols:
                    allowed = set(wl.symbols)
                    items = [s for s in items if s.broker_symbol in allowed]

        if category is not None:
            items = [s for s in items if s.category == category]
        if provider:
            pq = provider.strip().lower()
            items = [s for s in items if s.provider.lower() == pq]
        if market:
            mq = market.strip().upper()
            if mq == "CRYPTO":
                items = [s for s in items if "CRYPTO" in s.market.upper() or s.category == InstrumentCategory.CRYPTO]
            else:
                items = [s for s in items if s.market.upper() == mq]
        if data_state:
            dq = data_state.strip().upper()
            items = [s for s in items if s.data_state.upper() == dq]
        if status is not None:
            items = [s for s in items if s.scanner_status == status]
        if min_spread is not None:
            items = [s for s in items if (s.spread_points or 0.0) >= min_spread]
        if max_spread is not None:
            items = [
                s for s in items if s.spread_points is not None and s.spread_points <= max_spread
            ]
        if max_freshness is not None:
            items = [
                s
                for s in items
                if s.freshness_seconds is not None and s.freshness_seconds <= max_freshness
            ]
        if min_volatility is not None:
            items = [s for s in items if s.volatility_pct >= min_volatility]
        if search:
            q_parts = [p.strip().upper() for p in search.split(",") if p.strip()]
            if q_parts:
                items = [
                    s
                    for s in items
                    if any(
                        q in s.broker_symbol.upper() or q in s.internal_symbol.upper()
                        for q in q_parts
                    )
                ]

        if sort_by == "symbol":
            items.sort(key=lambda s: (s.broker_symbol, s.provider))
        elif sort_by == "activity":
            items.sort(key=lambda s: (-s.tick_updates_count, -abs(s.price_movement_pct)))
        elif sort_by == "volatility":
            items.sort(key=lambda s: -s.volatility_pct)

        total = len(items)
        return total, items[offset : offset + limit]

    def get_symbol_snapshot(
        self, broker_symbol: str, provider: str | None = None
    ) -> ScannerSnapshot | None:
        if provider:
            key = f"{provider}:{broker_symbol}"
            if key in self._multi_snapshots:
                return self._multi_snapshots[key]
            for k, v in self._multi_snapshots.items():
                if v.provider.lower() == provider.lower() and v.broker_symbol.upper() == broker_symbol.upper():
                    return v
        for v in self._multi_snapshots.values():
            if v.broker_symbol.upper() == broker_symbol.upper():
                return v
        return self._snapshots.get(broker_symbol)

    def get_symbol_detail(self, symbol: str, provider: str | None = None) -> dict[str, Any] | None:
        persisted = self.persistence.get_symbol_analysis(symbol, provider_id=provider)
        if persisted is not None:
            return persisted
        snap = self.get_symbol_snapshot(symbol, provider=provider)
        if snap is None:
            return None
        return {
            "provider_id": snap.provider,
            "symbol": snap.broker_symbol,
            "market": snap.market,
            "category": snap.category.value,
            "data_state": snap.data_state,
            "scanner_status": snap.scanner_status.value,
            "bid": snap.bid,
            "ask": snap.ask,
            "mid_price": snap.mid_price,
            "spread": snap.spread,
            "volume_type": snap.volume_type,
            "last_tick_utc": snap.last_tick_utc.isoformat() if snap.last_tick_utc else None,
            "freshness_seconds": snap.freshness_seconds,
            "candle_count": snap.candle_count,
            "latest_candle_utc": snap.latest_candle_utc.isoformat() if snap.latest_candle_utc else None,
            "timeframes_analyzed": snap.timeframes_analyzed,
            "indicator_status": snap.indicator_status,
            "indicators_summary": snap.indicators_summary,
            "mtf_agreement": snap.mtf_agreement,
            "mtf_conflicting": snap.mtf_conflicting,
            "market_regime": snap.market_regime,
            "patterns_count": snap.patterns_count,
            "patterns": [{"pattern_name": n} for n in snap.pattern_names],
            "signal_id": snap.signal_id,
            "signal_direction": snap.signal_direction,
            "signal_lifecycle": snap.signal_lifecycle,
            "rejection_reasons": snap.signal_rejection_reasons or snap.rejection_reasons,
            "ranking_score": snap.ranking_score,
            "execution_eligible": snap.execution_eligible,
            "analysis_error": snap.analysis_error,
            "analyzed_at_utc": snap.last_analysis_utc,
            "snapshot": snap.model_dump(mode="json"),
        }

    def get_timeframe_availability(self, broker_symbol: str) -> list[TimeframeAvailability]:
        """Report M02 timeframe availability from M01 checkpoints."""
        out: list[TimeframeAvailability] = []
        for tf_code in SUPPORTED_TIMEFRAMES:
            cp = self.sqlite.get_checkpoint(broker_symbol, tf_code)
            ts = datetime.fromisoformat(cp["last_timestamp_utc"]) if cp else None
            out.append(
                TimeframeAvailability(
                    timeframe=tf_code,
                    available=cp is not None,
                    latest_candle_utc=ts,
                    stale=(cp is None),
                )
            )
        return out

    def update_filters(self, new_config: ScannerFilterConfig) -> ScannerFilterConfig:
        self.filter_config = new_config
        self.condition_filter.config = new_config
        self.ranker.filter_config = new_config
        return self.filter_config
