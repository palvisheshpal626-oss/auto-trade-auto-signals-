"""Centralized Data Source Registry, Probing, Fusion, Fallback, and Audit Engine."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from typing import Any

import httpx
from loguru import logger

from app.data_intelligence.connectors import (
    USER_AGENT,
    BaseDataConnector,
    BinanceFuturesConnector,
    BinancePublicConnector,
    BiquoteMarketDataConnector,
    CoinbasePublicConnector,
    CoinGeckoFreeConnector,
    ConnectorProbeResult,
    FrankfurterEcbConnector,
    FredPublicCsvConnector,
    GdeltNewsConnector,
    KrakenPublicConnector,
    OpenExchangeRatesFreeConnector,
    WorldBankMacroConnector,
)
from app.data_intelligence.fusion import DataFusionEngine, FallbackEngine
from app.data_intelligence.models import (
    DataClassification,
    DataSourceRecord,
    NormalizedMarketRecord,
    ProviderAuditEntry,
    SourceStatus,
)
from app.data_intelligence.research_engine import AutonomousResearchEngine


class DataIntelligenceEngine:
    """Coordinates provider registry, health checks, data fusion, fallback, and research."""

    def __init__(
        self,
        market_data_engine: Any = None,
        scanner_engine: Any = None,
        sqlite_store: Any = None,
        news_macro_engine: Any = None,
    ) -> None:
        self.market_data = market_data_engine
        self.scanner = scanner_engine
        self.sqlite = sqlite_store
        self.news_macro = news_macro_engine
        self.fusion = DataFusionEngine()
        self.fallback = FallbackEngine()
        self.research = AutonomousResearchEngine()
        self.audit_log: list[ProviderAuditEntry] = []
        self.last_sync_utc: datetime | None = None
        self._task: asyncio.Task[None] | None = None
        self._running = False

        # Register external free connectors
        self.connectors: dict[str, BaseDataConnector] = {}
        for conn in [
            BinancePublicConnector(),
            BinanceFuturesConnector(),
            BiquoteMarketDataConnector(),
            KrakenPublicConnector(),
            CoinbasePublicConnector(),
            CoinGeckoFreeConnector(),
            FrankfurterEcbConnector(),
            OpenExchangeRatesFreeConnector(),
            WorldBankMacroConnector(),
            GdeltNewsConnector(),
            FredPublicCsvConnector(),
        ]:
            self.connectors[conn.source.id] = conn

        from app.data_intelligence.multi_market import MultiMarketIntelligenceEngine
        self.multi_market = MultiMarketIntelligenceEngine(
            self, sqlite=self.sqlite, news_macro=self.news_macro
        )

        # Register internal MT5 Broker source (authoritative for MT5 execution prices)
        self.mt5_source = DataSourceRecord(
            id="mt5_broker_terminal",
            name="MetaTrader 5 Broker Terminal",
            category="BROKER",
            api_url="ipc://MetaTrader5",
            docs_url="https://www.mql5.com/en/docs/python_metatrader5",
            data_types=["BROKER_QUOTES", "OHLC_CANDLES", "TICK_VOLUME", "POSITIONS", "ORDERS"],
            supported_instruments=[
                "EURUSD",
                "GBPUSD",
                "USDJPY",
                "XAUUSD",
                "13,134+ Broker Symbols",
            ],
            supported_markets=["FOREX", "METALS", "INDICES", "BROKER_CRYPTO"],
            is_realtime=True,
            historical_available=True,
            auth_required=True,
            api_key_status="CONFIGURED",
            rate_limit_desc="Local IPC terminal connection",
            free_plan_restrictions="MetaQuotes-Demo / broker-supplied symbols only",
            license_attribution="MetaQuotes MetaTrader 5 Terminal",
            classification=DataClassification.BROKER_MT5,
            priority=0,
        )

    def _all_sources(self) -> list[DataSourceRecord]:
        return [self.mt5_source] + [c.source for c in self.connectors.values()]

    def _record_audit(
        self,
        provider_id: str,
        endpoint: str,
        status_code: int | None,
        latency_ms: float,
        success: bool,
        error: str | None = None,
    ) -> None:
        self.audit_log.insert(
            0,
            ProviderAuditEntry(
                provider_id=provider_id,
                endpoint=endpoint,
                status_code=status_code,
                latency_ms=round(latency_ms, 2),
                success=success,
                error=error,
            ),
        )
        self.audit_log = self.audit_log[:250]

    def _update_mt5_source_status(self) -> None:
        now = datetime.now(UTC)
        self.mt5_source.total_requests += 1
        if self.market_data is not None:
            hc = self.market_data.mt5.health_check()
            if hc.get("status") == "connected":
                self.mt5_source.status = SourceStatus.HEALTHY
                self.mt5_source.last_success_utc = now
                self.mt5_source.last_error = None
                self.mt5_source.freshness_sec = 0.0
                self.mt5_source.reliability_score = 100.0
                return
            self.mt5_source.status = SourceStatus.DISCONNECTED
            self.mt5_source.last_failure_utc = now
            self.mt5_source.last_error = str(hc.get("error") or "MT5 terminal disconnected")
        else:
            self.mt5_source.status = SourceStatus.DISCONNECTED

    def _apply_probe(self, source: DataSourceRecord, res: ConnectorProbeResult) -> None:
        now = datetime.now(UTC)
        source.total_requests += 1
        source.quota_used_today += 1
        prev_status = source.status
        source.status = res.status

        if res.status in (SourceStatus.HEALTHY, SourceStatus.CONNECTED):
            source.last_success_utc = now
            source.last_error = None
            source.freshness_sec = 0.0
            n = source.total_requests
            source.avg_latency_ms = round(
                ((source.avg_latency_ms * (n - 1)) + res.latency_ms) / max(n, 1), 2
            )
        else:
            source.failed_requests += 1
            source.last_failure_utc = now
            source.last_error = res.error
            if prev_status in (SourceStatus.HEALTHY, SourceStatus.CONNECTED):
                self.fallback.select_fallback(
                    source, self._all_sources(), symbol="MARKET", data_type=source.data_types[0]
                )

        if source.total_requests > 0:
            ok_ratio = (source.total_requests - source.failed_requests) / source.total_requests
            source.reliability_score = round(ok_ratio * 100.0, 1)

        self._record_audit(
            provider_id=source.id,
            endpoint=source.api_url,
            status_code=200 if res.status == SourceStatus.HEALTHY else None,
            latency_ms=res.latency_ms,
            success=res.status in (SourceStatus.HEALTHY, SourceStatus.CONNECTED),
            error=res.error,
        )

    async def probe_all(self) -> list[dict[str, Any]]:
        """Run polite concurrent health probes across all registered providers."""
        self._update_mt5_source_status()
        async with httpx.AsyncClient(
            timeout=8.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        ) as client:

            async def _probe_one(conn: BaseDataConnector) -> None:
                if conn.source.status == SourceStatus.DISABLED:
                    return
                res = await conn.probe_health(client)
                self._apply_probe(conn.source, res)

            await asyncio.gather(*[_probe_one(c) for c in self.connectors.values()])

        self.last_sync_utc = datetime.now(UTC)
        return [s.model_dump(mode="json") for s in self._all_sources()]

    async def probe_provider(self, provider_id: str) -> dict[str, Any] | None:
        if provider_id == self.mt5_source.id:
            self._update_mt5_source_status()
            return self.mt5_source.model_dump(mode="json")
        conn = self.connectors.get(provider_id)
        if conn is None:
            return None
        async with httpx.AsyncClient(
            timeout=8.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        ) as client:
            res = await conn.probe_health(client)
            self._apply_probe(conn.source, res)
        return conn.source.model_dump(mode="json")

    async def fetch_fused_crypto_quote(self, symbol: str = "BTCUSDT") -> dict[str, Any]:
        """Fetch live quotes from Binance/Kraken/Coinbase and compare without averaging."""
        records: list[NormalizedMarketRecord] = []
        async with httpx.AsyncClient(timeout=6.0, headers={"User-Agent": USER_AGENT}) as client:
            for cid in ("binance_spot_public",):
                conn = self.connectors.get(cid)
                if conn is not None:
                    t0 = time.perf_counter()
                    try:
                        rec = await conn.fetch_quote(client, symbol)
                        if rec is not None:
                            records.append(rec)
                            self._record_audit(
                                cid,
                                f"{conn.source.api_url}/ticker/bookTicker",
                                200,
                                (time.perf_counter() - t0) * 1000,
                                True,
                            )
                    except Exception as exc:
                        self._record_audit(
                            cid,
                            conn.source.api_url,
                            None,
                            (time.perf_counter() - t0) * 1000,
                            False,
                            str(exc),
                        )
        return self.fusion.compare_quotes(symbol, records)

    async def start(self) -> None:
        self._running = True
        self._task = asyncio.create_task(self._background_loop(), name="data_intelligence_probe")
        await self.multi_market.start()
        logger.info(
            "DataIntelligenceEngine started (%d providers registered).", len(self._all_sources())
        )

    async def shutdown(self) -> None:
        self._running = False
        await self.multi_market.shutdown()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _background_loop(self) -> None:
        # Initial probe shortly after startup, then every 5 minutes (rate-limit safe)
        await asyncio.sleep(2.0)
        while self._running:
            try:
                await self.probe_all()
                await self.multi_market.run_full_refresh()
            except Exception as exc:
                logger.warning("DataIntelligenceEngine probe loop error: %s", exc)
            await asyncio.sleep(300.0)

    def get_dashboard_summary(self) -> dict[str, Any]:
        sources = self._all_sources()
        self._update_mt5_source_status()
        healthy = sum(
            1 for s in sources if s.status in (SourceStatus.HEALTHY, SourceStatus.CONNECTED)
        )
        failed = sum(
            1
            for s in sources
            if s.status
            in (SourceStatus.DISCONNECTED, SourceStatus.INVALID_RESPONSE, SourceStatus.DEGRADED)
        )
        rate_limited = sum(1 for s in sources if s.status == SourceStatus.RATE_LIMITED)
        realtime_count = sum(1 for s in sources if s.is_realtime)
        delayed_count = len(sources) - realtime_count

        scanner_ov = self.scanner.get_overview() if self.scanner is not None else None
        return {
            "total_discovered_providers": len(sources),
            "connected_providers": healthy,
            "healthy_providers": healthy,
            "failed_providers": failed,
            "rate_limited_providers": rate_limited,
            "active_data_streams": sum(
                1
                for s in sources
                if s.is_realtime and s.status in (SourceStatus.HEALTHY, SourceStatus.CONNECTED)
            ),
            "available_forex_instruments": scanner_ov.active_forex if scanner_ov else 0,
            "available_crypto_instruments": scanner_ov.active_crypto if scanner_ov else 0,
            "historical_data_providers": sum(1 for s in sources if s.historical_available),
            "realtime_sources": realtime_count,
            "delayed_sources": delayed_count,
            "last_sync_utc": self.last_sync_utc.isoformat() if self.last_sync_utc else None,
            "fallback_events_count": len(self.fallback.events),
            "discovered_github_repos": len(self.research.repos),
            "pending_integration_reviews": sum(
                1 for r in self.research.review_queue if r.status == "PENDING"
            ),
            "providers": [s.model_dump(mode="json") for s in sources],
            "fallback_events": [e.model_dump(mode="json") for e in self.fallback.events[:25]],
            "github_repos": [r.model_dump(mode="json") for r in self.research.repos],
            "review_queue": [r.model_dump(mode="json") for r in self.research.review_queue],
            "audit_log": [a.model_dump(mode="json") for a in self.audit_log[:30]],
            "multi_market": self.multi_market.get_overview(),
        }
