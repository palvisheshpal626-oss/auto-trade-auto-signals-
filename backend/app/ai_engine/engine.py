"""M11 AI/ML Engine, 15 Specialist Agents & Local RAG Coordinator."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loguru import logger

from app.ai_engine.agents import (
    AGENT_SPECS,
    LangGraphAgentOrchestrator,
    LocalLLMGateway,
)
from app.ai_engine.features import FeatureEngineeringPipeline
from app.ai_engine.ml_models import (
    RegimeDetectionEngine,
    TrendForecastingEngine,
    VolatilityForecastingEngine,
    inspect_hardware,
)
from app.ai_engine.models import (
    CalibratedProbabilityReport,
    DriftReport,
    ExplainabilityReport,
    FinalIntelligenceReport,
    HardwareProfile,
    RegimePrediction,
    TrendForecast,
    VolatilityForecast,
)
from app.ai_engine.monitoring_xai import (
    AnomalyDetectionEngine,
    DriftDetectionEngine,
    ExplainabilityEngine,
    MLflowTrackerAndRegistry,
)
from app.ai_engine.rag_store import LocalRAGStore
from app.intelligence.chart_ta.engine import ChartAnalysisEngine
from app.intelligence.news_macro.engine import NewsMacroEngine
from app.intelligence.order_flow.engine import OrderFlowEngine
from app.intelligence.smc_pa.engine import SMCEngine
from app.market_data.engine import MarketDataEngine
from app.market_data.models import NormalizedCandle
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore

KEY_AI_OVERVIEW = "aits:ai:overview"
KEY_AI_REPORT_PREFIX = "aits:ai:report:"


class AIEngine:
    """Centralized M11 AI/ML Prediction, Explainability, RAG & 15-Agent Engine."""

    def __init__(
        self,
        market_data: MarketDataEngine,
        chart_ta: ChartAnalysisEngine,
        smc: SMCEngine,
        order_flow: OrderFlowEngine,
        news_macro: NewsMacroEngine,
        redis: RedisStore,
        sqlite: SQLiteStore,
        supabase: SupabaseStore,
        data_dir: Path,
        ollama_base_url: str = "http://127.0.0.1:11434",
        execution_mode: str = "AUTO",
    ) -> None:
        self.market_data = market_data
        self.chart_ta = chart_ta
        self.smc = smc
        self.order_flow = order_flow
        self.news_macro = news_macro
        self.redis = redis
        self.sqlite = sqlite
        self.supabase = supabase
        self.execution_mode = execution_mode

        self.features = FeatureEngineeringPipeline(chart_ta, smc, order_flow, news_macro)
        self.regime_engine = RegimeDetectionEngine()
        self.trend_engine = TrendForecastingEngine(self.features)
        self.vol_engine = VolatilityForecastingEngine()
        self.anomaly_engine = AnomalyDetectionEngine()
        self.drift_engine = DriftDetectionEngine()
        self.xai_engine = ExplainabilityEngine()
        self.registry = MLflowTrackerAndRegistry(
            tracking_dir=data_dir / "mlflow", supabase=supabase
        )
        self.rag = LocalRAGStore(storage_dir=data_dir / "rag")
        self.llm_gateway = LocalLLMGateway(base_url=ollama_base_url)
        self.orchestrator = LangGraphAgentOrchestrator(rag=self.rag, llm_gateway=self.llm_gateway)

        self.hardware: HardwareProfile = inspect_hardware(execution_mode=execution_mode)
        self.latest_regimes: dict[str, RegimePrediction] = {}
        self.latest_trends: dict[str, TrendForecast] = {}
        self.latest_vols: dict[str, VolatilityForecast] = {}
        self.latest_calibrations: dict[str, CalibratedProbabilityReport] = {}
        self.latest_reports: dict[str, FinalIntelligenceReport] = {}

    async def start(self) -> None:
        """Initialize RAG built-in rules, probe Ollama, and refresh hardware profile."""
        self.rag.seed_builtin_trading_rules()
        ollama_ok, ollama_models = await self.llm_gateway.probe()
        self.hardware.ollama_installed = ollama_ok
        self.hardware.ollama_models = ollama_models
        logger.info(
            "M11 AIEngine started (mode={}, gpu={}, ollama={}, rag_docs={}).",
            self.hardware.execution_mode,
            self.hardware.gpu_name or "None",
            ollama_ok,
            len(self.rag.documents),
        )

    def _get_candles(
        self, symbol: str, timeframe: str = "M15", count: int = 250
    ) -> list[NormalizedCandle]:
        return self.chart_ta.get_candles(symbol, timeframe=timeframe, count=count)

    async def evaluate_ml(
        self,
        symbol: str,
        timeframe: str = "M15",
        candles: list[NormalizedCandle] | None = None,
        horizon_bars: int = 5,
        model_family: str = "xgboost",
    ) -> dict[str, Any]:
        """Run Regime, Trend+Calibration, Volatility, Anomaly, Drift & SHAP for a symbol."""
        c_list = candles or self._get_candles(symbol, timeframe=timeframe, count=250)
        regime = self.regime_engine.predict(symbol, timeframe, c_list)
        vol = self.vol_engine.forecast(symbol, timeframe, c_list, horizon_bars=horizon_bars)
        anomalies = self.anomaly_engine.detect(symbol, timeframe, c_list)

        trend, cal, train_meta = self.trend_engine.train_and_forecast(
            symbol=symbol,
            timeframe=timeframe,
            candles=c_list,
            horizon_bars=horizon_bars,
            model_family=model_family,
        )

        # Register run in MLflow & local registry
        entry = self.registry.log_training_run(
            model_id=cal.model_id,
            name=f"{symbol} {timeframe} {model_family}",
            model_family=trend.model_family,
            version=trend.model_version,
            params={"symbol": symbol, "timeframe": timeframe, "horizon_bars": horizon_bars},
            metrics=train_meta.get("metrics", {}),
            calibration_metrics={
                "brier_score": cal.brier_score or 0.0,
                "ece": cal.ece or 0.0,
            },
        )

        # Drift & XAI when model artifacts exist in memory
        drift: DriftReport | None = None
        xai: ExplainabilityReport | None = None
        cached = self.trend_engine._last_trained_models.get(cal.model_id)
        if cached is not None:
            X_train = cached["X_train"]
            X_latest = cached["X_latest"]
            feat_names = cached["feature_names"]
            if len(X_train) >= 30:
                mid = len(X_train) // 2
                drift = self.drift_engine.check_drift(
                    model_id=cal.model_id,
                    X_ref=X_train[:mid],
                    X_curr=X_train[mid:],
                    feature_names=feat_names,
                )
            xai = self.xai_engine.explain(
                prediction_id=trend.prediction_id,
                model_id=cal.model_id,
                clf=cached["clf"],
                X_train=X_train,
                X_sample=X_latest,
                feature_names=feat_names,
                method="SHAP",
            )

        self.latest_regimes[symbol] = regime
        self.latest_trends[symbol] = trend
        self.latest_vols[symbol] = vol
        self.latest_calibrations[cal.model_id] = cal

        return {
            "regime": regime,
            "trend": trend,
            "volatility": vol,
            "calibration": cal,
            "anomalies": anomalies,
            "drift": drift,
            "explainability": xai,
            "registry_entry": entry,
        }

    async def run_full_intelligence(
        self,
        symbol: str,
        timeframe: str = "M15",
        candles: list[NormalizedCandle] | None = None,
        scanner_snapshot: dict[str, Any] | None = None,
        timeout_seconds: float = 5.0,
    ) -> FinalIntelligenceReport:
        """Execute M03-M10 feature extraction, M11 ML models, and 15-agent LangGraph."""
        c_list = candles or self._get_candles(symbol, timeframe=timeframe, count=250)
        feat = await self.features.build_live_snapshot(symbol, timeframe=timeframe, candles=c_list)
        ml_res = await self.evaluate_ml(symbol, timeframe=timeframe, candles=c_list)

        resolved_scanner = scanner_snapshot
        if resolved_scanner is None and getattr(self, "scanner_ref", None) is not None:
            snap_obj = self.scanner_ref.get_symbol_snapshot(symbol)
            if snap_obj is not None:
                resolved_scanner = snap_obj.model_dump(mode="json")

        open_pos_list: list[dict[str, Any]] | None = None
        if getattr(self, "execution_ref", None) is not None:
            open_pos_list = [
                p.model_dump(mode="json")
                for p in getattr(self.execution_ref, "positions", {}).values()
                if getattr(p, "status", "") == "OPEN"
            ]

        ctx = {
            "feature_snapshot": feat,
            "regime": ml_res["regime"],
            "trend_forecast": ml_res["trend"],
            "volatility_forecast": ml_res["volatility"],
            "calibrated_probability": ml_res["calibration"],
            "anomalies": ml_res["anomalies"],
            "drift_status": ml_res["drift"],
            "explainability": ml_res["explainability"],
            "scanner_snapshot": resolved_scanner,
            "mt5_health": self.market_data.mt5.health_check(),
            "upcoming_events_count": len(self.news_macro.calendar.list_events()),
            "open_positions": open_pos_list,
        }
        report = await self.orchestrator.run_analysis(
            symbol=symbol, timeframe=timeframe, context=ctx, timeout_seconds=timeout_seconds
        )
        self.latest_reports[report.report_id] = report
        await self.redis.set_json(
            f"{KEY_AI_REPORT_PREFIX}{symbol}",
            report.model_dump(mode="json"),
            ttl_seconds=300,
        )
        return report

    def overview(self) -> dict[str, Any]:
        return {
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "hardware": self.hardware.model_dump(mode="json"),
            "agent_count": len(AGENT_SPECS),
            "models_registered": len(self.registry.models),
            "experiments_logged": len(self.registry.experiments),
            "rag_status": self.rag.status().model_dump(mode="json"),
            "latest_regimes": {
                k: v.model_dump(mode="json") for k, v in self.latest_regimes.items()
            },
            "latest_trends": {k: v.model_dump(mode="json") for k, v in self.latest_trends.items()},
            "latest_vols": {k: v.model_dump(mode="json") for k, v in self.latest_vols.items()},
        }
