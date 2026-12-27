"""FastAPI Application Entrypoint for the AI Autonomous Trading System."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from app.ai_engine.engine import AIEngine
from app.analytics.engine import PortfolioAnalyticsEngine
from app.api.ai_routes import router as ai_router
from app.api.analysis_routes import router as analysis_router
from app.api.autonomous_routes import router as autonomous_router
from app.api.backtesting_routes import router as backtesting_router
from app.api.crypto_futures_routes import router as crypto_futures_router
from app.api.data_intelligence_routes import router as data_intelligence_router
from app.api.execution_routes import router as execution_router
from app.api.exchange_execution_routes import router as exchange_execution_router
from app.api.fund_manager_routes import router as fund_manager_router
from app.api.market_routes import router as market_router
from app.api.news_calendar_routes import router as news_calendar_router
from app.api.opportunity_routes import router as opportunity_router
from app.api.optimizer_routes import router as optimizer_router
from app.api.microstructure_routes import router as microstructure_router
from app.api.order_flow_routes import router as order_flow_router
from app.api.phase55_routes import router as phase55_router
from app.api.phase56_routes import router as phase56_router
from app.api.phase58_routes import router as phase58_router
from app.api.phase59_routes import router as phase59_router
from app.api.phase60_routes import router as phase60_router
from app.api.shadow_live_routes import router as shadow_live_router
from app.api.paper_routes import router as paper_router
from app.api.platform_routes import router as platform_router
from app.api.quant_research_routes import router as quant_research_router
from app.api.risk_routes import router as risk_router
from app.api.capital_routes import router as capital_router
from app.api.trade_readiness_routes import router as trade_readiness_router
from app.api.readiness_certification_routes import router as readiness_certification_router
from app.api.universal_intelligence_routes import router as universal_intelligence_router
from app.api.routes import router as system_router
from app.api.scanner_routes import router as scanner_router
from app.api.smc_routes import router as smc_router
from app.api.strategy_routes import router as strategy_router
from app.api.voice_routes import router as voice_router
from app.config import REPO_ROOT, Settings, get_settings
from app.core.audit import AuditLogService
from app.core.container import ServiceContainer
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.data_intelligence.engine import DataIntelligenceEngine
from app.execution.engine import MT5ExecutionEngine
from app.fund_manager.engine import AutonomousFundManager
from app.intelligence.chart_ta.engine import ChartAnalysisEngine
from app.intelligence.news_macro.engine import NewsMacroEngine
from app.intelligence.order_flow.engine import OrderFlowEngine
from app.intelligence.smc_pa.engine import SMCEngine
from app.learning.engine import SelfLearningEngine
from app.market_data.engine import MarketDataEngine
from app.market_data.mt5_service import MT5Service
from app.opportunities.engine import GlobalOpportunityEngine
from app.paper_trading.engine import PaperTradingEngine
from app.persistence.duckdb_store import DuckDBStore
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore
from app.persistence.sync_worker import SupabaseSyncEngine
from app.quant_research.engine import QuantResearchEngine
from app.research.engine import BacktestLabEngine
from app.research.optimizer.engine import OptunaOptimizerEngine
from app.risk.engine import IndependentRiskEngine
from app.scanner.engine import MultiMarketScannerEngine
from app.strategies.engine import StrategyPlatformEngine


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct and configure the FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(log_level=cfg.LOG_LEVEL, log_dir=cfg.log_dir_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("Starting {} v{} ({})", cfg.APP_NAME, cfg.APP_VERSION, cfg.ENVIRONMENT)
        mt5_svc = MT5Service(
            terminal_path=cfg.MT5_TERMINAL_PATH,
            login=cfg.MT5_LOGIN,
            password=cfg.MT5_PASSWORD.get_secret_value(),
            server=cfg.MT5_SERVER,
            timeout_ms=cfg.MT5_TIMEOUT_MS,
        )
        sqlite_store = SQLiteStore(db_path=cfg.sqlite_file)
        redis_store = RedisStore(url=cfg.REDIS_URL, enabled=cfg.REDIS_ENABLED)
        market_data_engine = MarketDataEngine(
            mt5=mt5_svc,
            redis=redis_store,
            sqlite=sqlite_store,
        )
        scanner_engine = MultiMarketScannerEngine(
            market_data=market_data_engine,
            redis=redis_store,
            sqlite=sqlite_store,
        )
        supa_store = SupabaseStore(
            url=cfg.SUPABASE_URL,
            service_role_key=cfg.SUPABASE_SERVICE_ROLE_KEY.get_secret_value(),
        )
        chart_ta_engine = ChartAnalysisEngine(
            market_data=market_data_engine,
            redis=redis_store,
            supabase=supa_store,
            snapshot_dir=REPO_ROOT / "data" / "snapshots",
        )
        smc_engine = SMCEngine(
            market_data=market_data_engine,
            chart_ta=chart_ta_engine,
            redis=redis_store,
        )
        order_flow_engine = OrderFlowEngine(
            market_data=market_data_engine,
            chart_ta=chart_ta_engine,
            smc=smc_engine,
            redis=redis_store,
        )
        news_macro_engine = NewsMacroEngine(
            market_data=market_data_engine,
            redis=redis_store,
            sqlite=sqlite_store,
            supabase=supa_store,
            finnhub_api_key=cfg.FINNHUB_API_KEY.get_secret_value(),
            newsapi_key=cfg.NEWSAPI_KEY.get_secret_value(),
            fred_api_key=cfg.FRED_API_KEY.get_secret_value(),
            enable_scheduler=True,
        )
        ai_engine = AIEngine(
            market_data=market_data_engine,
            chart_ta=chart_ta_engine,
            smc=smc_engine,
            order_flow=order_flow_engine,
            news_macro=news_macro_engine,
            redis=redis_store,
            sqlite=sqlite_store,
            supabase=supa_store,
            data_dir=REPO_ROOT / "data",
        )
        strategy_engine = StrategyPlatformEngine(
            ai_engine=ai_engine,
            redis=redis_store,
            sqlite=sqlite_store,
            supabase=supa_store,
        )
        duckdb_store = DuckDBStore(db_path=cfg.duckdb_file, parquet_dir=cfg.parquet_dir_path)
        backtest_lab_engine = BacktestLabEngine(
            market_data=market_data_engine,
            strategy_engine=strategy_engine,
            sqlite_store=sqlite_store,
            duckdb_store=duckdb_store,
            redis_store=redis_store,
            supabase_store=supa_store,
        )
        optimizer_engine = OptunaOptimizerEngine(backtest_lab=backtest_lab_engine)
        paper_engine = PaperTradingEngine(
            backtest_lab=backtest_lab_engine,
            optimizer=optimizer_engine,
        )
        risk_engine = IndependentRiskEngine(
            market_data=market_data_engine,
            news_macro=news_macro_engine,
            data_manager=backtest_lab_engine.data_manager,
            sqlite_store=sqlite_store,
            redis_store=redis_store,
            supabase_store=supa_store,
        )
        risk_engine.attach_paper_broker(paper_engine.broker)
        paper_engine.attach_risk_engine(risk_engine)
        execution_engine = MT5ExecutionEngine(
            mt5=mt5_svc,
            risk_engine=risk_engine,
            sqlite_store=sqlite_store,
            redis_store=redis_store,
            supabase_store=supa_store,
        )
        from app.execution.exchange_orchestrator import ExchangeExecutionOrchestrator

        exchange_execution = ExchangeExecutionOrchestrator(
            vault_dir=cfg.sqlite_file.parent.parent / "secrets",
            settings=cfg,
            sqlite_store=sqlite_store,
            risk_engine=risk_engine,
        )
        portfolio_engine = PortfolioAnalyticsEngine(
            paper_engine=paper_engine,
            execution_engine=execution_engine,
        )
        learning_engine = SelfLearningEngine(
            paper_engine=paper_engine,
            sqlite_store=sqlite_store,
        )
        learning_engine.execution = execution_engine
        ai_engine.scanner_ref = scanner_engine
        ai_engine.execution_ref = execution_engine
        audit_service = AuditLogService(sqlite_store=sqlite_store)
        sync_worker = SupabaseSyncEngine(
            sqlite_store=sqlite_store,
            supabase_store=supa_store,
        )
        container = ServiceContainer(
            settings=cfg,
            sqlite=sqlite_store,
            duckdb=duckdb_store,
            redis=redis_store,
            supabase=supa_store,
            mt5=mt5_svc,
            market_data=market_data_engine,
            scanner=scanner_engine,
            chart_ta=chart_ta_engine,
            smc=smc_engine,
            order_flow=order_flow_engine,
            news_macro=news_macro_engine,
            ai_engine=ai_engine,
            strategies=strategy_engine,
            backtest_lab=backtest_lab_engine,
            optimizer=optimizer_engine,
            paper_trading=paper_engine,
            risk_engine=risk_engine,
            execution=execution_engine,
        exchange_execution=exchange_execution,
            portfolio=portfolio_engine,
            learning=learning_engine,
            audit=audit_service,
            sync_worker=sync_worker,
            data_intelligence=DataIntelligenceEngine(
                market_data_engine=market_data_engine,
                scanner_engine=scanner_engine,
                sqlite_store=sqlite_store,
                news_macro_engine=news_macro_engine,
            ),
        )
        container.opportunities = GlobalOpportunityEngine(container)
        container.fund_manager = AutonomousFundManager(container)
        container.quant_research = QuantResearchEngine(container)
        await container.startup()
        app.state.services = container
        try:
            yield
        finally:
            logger.info("Shutting down {}...", cfg.APP_NAME)
            await container.shutdown()

    app = FastAPI(
        title=cfg.APP_NAME,
        version=cfg.APP_VERSION,
        description="Localhost Quantitative & Autonomous Trading System API (Phase 1 Foundation)",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(system_router)
    app.include_router(market_router)
    app.include_router(scanner_router)
    app.include_router(analysis_router)
    app.include_router(smc_router)
    app.include_router(order_flow_router)
    app.include_router(microstructure_router, prefix="/api/v1")
    app.include_router(phase55_router, prefix="/api/v1")
    app.include_router(phase56_router, prefix="/api/v1")
    app.include_router(phase58_router, prefix="/api/v1")
    app.include_router(phase59_router, prefix="/api/v1")
    app.include_router(phase60_router, prefix="/api/v1")
    app.include_router(shadow_live_router, prefix="/api/v1")
    app.include_router(news_calendar_router)
    app.include_router(ai_router)
    app.include_router(strategy_router)
    app.include_router(backtesting_router)
    app.include_router(optimizer_router)
    app.include_router(paper_router)
    app.include_router(risk_router)
    app.include_router(capital_router)
    app.include_router(trade_readiness_router)
    app.include_router(readiness_certification_router)
    app.include_router(universal_intelligence_router)
    app.include_router(execution_router)
    app.include_router(exchange_execution_router)
    app.include_router(crypto_futures_router)
    app.include_router(platform_router)
    app.include_router(data_intelligence_router)
    app.include_router(opportunity_router)
    app.include_router(fund_manager_router)
    app.include_router(quant_research_router)
    app.include_router(voice_router)
    app.include_router(autonomous_router)

    return app


app = create_app()
