"""Application Service Container and FastAPI Dependency Injection."""

from dataclasses import dataclass
from typing import Any

from fastapi import Request

from app.ai_engine.engine import AIEngine
from app.analytics.engine import PortfolioAnalyticsEngine
from app.config import Settings
from app.core.audit import AuditLogService
from app.execution.engine import MT5ExecutionEngine
from app.intelligence.chart_ta.engine import ChartAnalysisEngine
from app.intelligence.news_macro.engine import NewsMacroEngine
from app.intelligence.order_flow.engine import OrderFlowEngine
from app.intelligence.smc_pa.engine import SMCEngine
from app.learning.engine import SelfLearningEngine
from app.market_data.engine import MarketDataEngine
from app.market_data.mt5_service import MT5Service
from app.paper_trading.engine import PaperTradingEngine
from app.persistence.duckdb_store import DuckDBStore
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore
from app.persistence.sync_worker import SupabaseSyncEngine
from app.research.engine import BacktestLabEngine
from app.research.optimizer.engine import OptunaOptimizerEngine
from app.risk.engine import IndependentRiskEngine
from app.scanner.engine import MultiMarketScannerEngine
from app.strategies.engine import StrategyPlatformEngine


@dataclass
class ServiceContainer:
    """Holds initialized Phase 1–3 infrastructure services."""

    settings: Settings
    sqlite: SQLiteStore
    duckdb: DuckDBStore
    redis: RedisStore
    supabase: SupabaseStore
    mt5: MT5Service
    market_data: MarketDataEngine
    scanner: MultiMarketScannerEngine
    chart_ta: ChartAnalysisEngine
    smc: SMCEngine
    order_flow: OrderFlowEngine
    news_macro: NewsMacroEngine
    ai_engine: AIEngine
    strategies: StrategyPlatformEngine
    backtest_lab: BacktestLabEngine
    optimizer: OptunaOptimizerEngine
    paper_trading: PaperTradingEngine
    risk_engine: IndependentRiskEngine
    execution: MT5ExecutionEngine
    portfolio: PortfolioAnalyticsEngine
    learning: SelfLearningEngine
    audit: AuditLogService
    sync_worker: SupabaseSyncEngine
    data_intelligence: Any = None
    opportunities: Any = None
    fund_manager: Any = None
    quant_research: Any = None
    risk_authority: Any = None
    strategy_validation_gate: Any = None
    autonomous_controller: Any = None
    pattern_scanner: Any = None
    signal_engine: Any = None
    exchange_execution: Any = None
    crypto_futures: Any = None

    def sync_authoritative_risk(self) -> None:
        """Propagate AuthoritativeRiskConfig to M18, FundManager, and GlobalOpportunityEngine."""
        if self.risk_authority is None:
            return
        cfg = self.risk_authority.config
        if getattr(self, "risk_engine", None) is not None:
            s = self.risk_engine.settings
            s.max_risk_per_trade_pct = cfg.max_risk_per_trade_pct
            s.max_daily_loss_pct = cfg.max_daily_loss_pct
            s.max_total_drawdown_pct = cfg.max_overall_drawdown_pct
            s.max_open_positions = cfg.max_open_positions
            s.max_daily_trades = cfg.max_trades_per_day
            s.max_consecutive_losses = cfg.max_consecutive_losses
            s.min_risk_reward = cfg.min_reward_risk
        if getattr(self, "opportunities", None) is not None:
            self.opportunities.min_rr = cfg.min_reward_risk
        if getattr(self, "fund_manager", None) is not None:
            rp = self.fund_manager.risk_profile
            rp.risk_per_trade_pct = cfg.max_risk_per_trade_pct
            rp.max_open_risk_pct = cfg.max_open_risk_pct
            rp.max_open_positions = cfg.max_open_positions
            rp.max_daily_drawdown_pct = cfg.max_daily_loss_pct
            rp.min_opportunity_score = cfg.min_opportunity_score
            rp.min_rr_ratio = cfg.min_reward_risk

    async def startup(self) -> None:
        """Initialize all foundation, M01-M24 services at FastAPI startup."""
        self.sqlite.initialize()
        from app.risk.authority import AuthoritativeRiskManager
        from app.strategies.validation_gate import StrategyValidationGate

        self.risk_authority = AuthoritativeRiskManager(self.sqlite)
        self.strategy_validation_gate = StrategyValidationGate(self.sqlite)
        # Sync M18 risk settings from authoritative config on startup
        self.sync_authoritative_risk()
        self.duckdb.initialize()
        await self.redis.connect()
        self.supabase.initialize()
        self.mt5.initialize()
        await self.market_data.start()
        await self.scanner.start()
        await self.news_macro.start()
        await self.ai_engine.start()
        await self.strategies.start()
        await self.backtest_lab.start()
        await self.optimizer.start()
        await self.paper_trading.start()
        await self.risk_engine.start()
        self.sync_authoritative_risk()
        await self.execution.start()
        self.learning.chart_ta = self.chart_ta
        await self.learning.start()
        await self.sync_worker.start()
        if self.data_intelligence is not None:
            await self.data_intelligence.start()
        if self.opportunities is not None:
            await self.opportunities.start()
        if self.fund_manager is not None:
            await self.fund_manager.start()
        if self.quant_research is not None:
            await self.quant_research.start()
        if self.pattern_scanner is None:
            from app.intelligence.chart_ta.pattern_scanner import MultiMarketPatternScanner
            self.pattern_scanner = MultiMarketPatternScanner(self)
        if self.signal_engine is None:
            from app.opportunities.signal_engine import UnifiedSignalLifecycleEngine
            self.signal_engine = UnifiedSignalLifecycleEngine(self)
        if self.autonomous_controller is None:
            from app.autonomous.controller import AutonomousMasterController
            self.autonomous_controller = AutonomousMasterController(self)
        # Attach all existing intelligence engines to M02 so M02 is the single multi-provider coordinator
        self.scanner.attach_engines(
            data_intelligence=self.data_intelligence,
            chart_ta=self.chart_ta,
            smc=self.smc,
            pattern_scanner=self.pattern_scanner,
            signal_engine=self.signal_engine,
            news_macro=self.news_macro,
            strategies=self.strategies,
        )
        try:
            import asyncio as _asyncio
            async def _init_patterns_and_signals() -> None:
                await _asyncio.sleep(10.0)
                try:
                    await self.pattern_scanner.scan_universe(timeframes=("M15", "H1", "H4"))
                    await self.signal_engine.generate_from_multi_market(run_pattern_scan=False)
                except Exception:
                    pass
            _asyncio.create_task(_init_patterns_and_signals(), name="mm_patterns_signals_init")
        except Exception:
            pass
        if getattr(self, "forward_monitor", None) is None:
            from app.autonomous.forward_monitor import ForwardTestMonitor
            self.forward_monitor = ForwardTestMonitor(sqlite_store=self.sqlite)
        await self.forward_monitor.start_worker(self, interval_seconds=15.0)
        if self.crypto_futures is None:
            from app.crypto_futures.engine import CryptoFuturesEngine
            self.crypto_futures = CryptoFuturesEngine(self)
        await self.crypto_futures.start()
        try:
            import asyncio as _asyncio
            from app.voice.moti_listener import moti_listener_service
            moti_listener_service.attach_services(self, _asyncio.get_running_loop())
            moti_listener_service.start(source="LOCAL_SOUNDDEVICE")
        except Exception:
            pass

    async def shutdown(self) -> None:
        """Cleanly close all connections at FastAPI shutdown."""
        try:
            from app.voice.moti_listener import moti_listener_service
            moti_listener_service.stop()
        except Exception:
            pass
        if self.autonomous_controller is not None and self.autonomous_controller.state in ("RUNNING", "PAUSED", "RECOVERING"):
            await self.autonomous_controller.stop()
        if getattr(self, "forward_monitor", None) is not None:
            await self.forward_monitor.stop_worker()
        if getattr(self, "crypto_futures", None) is not None:
            await self.crypto_futures.shutdown()
        if self.quant_research is not None:
            await self.quant_research.shutdown()
        if self.fund_manager is not None:
            await self.fund_manager.shutdown()
        if self.opportunities is not None:
            await self.opportunities.shutdown()
        if self.data_intelligence is not None:
            await self.data_intelligence.shutdown()
        await self.sync_worker.stop()
        await self.learning.stop()
        await self.execution.stop()
        await self.risk_engine.stop()
        await self.paper_trading.stop()
        await self.optimizer.stop()
        await self.backtest_lab.stop()
        await self.news_macro.shutdown()
        await self.scanner.shutdown()
        await self.market_data.shutdown()
        self.mt5.shutdown()
        await self.redis.close()


def get_services(request: Request) -> ServiceContainer:
    """FastAPI dependency returning the active ServiceContainer."""
    return request.app.state.services
