"""Typed Pydantic v2 Data Contracts for M11 AI/ML Engine, 15 Agents & Local RAG."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class MarketRegimeLabel(StrEnum):
    STRONG_UPTREND = "STRONG_UPTREND"
    WEAK_UPTREND = "WEAK_UPTREND"
    STRONG_DOWNTREND = "STRONG_DOWNTREND"
    WEAK_DOWNTREND = "WEAK_DOWNTREND"
    SIDEWAYS = "SIDEWAYS"
    RANGE_BOUND = "RANGE_BOUND"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    LOW_VOLATILITY = "LOW_VOLATILITY"
    BREAKOUT = "BREAKOUT"
    REVERSAL = "REVERSAL"
    COMPRESSION = "COMPRESSION"
    EXPANSION = "EXPANSION"
    UNCERTAIN = "UNCERTAIN"


class ModelStage(StrEnum):
    PRODUCTION = "PRODUCTION"
    CHALLENGER = "CHALLENGER"
    ARCHIVED = "ARCHIVED"


class ApprovalStatus(StrEnum):
    APPROVED = "APPROVED"
    PENDING_HUMAN_APPROVAL = "PENDING_HUMAN_APPROVAL"
    REJECTED = "REJECTED"


class AgentExecutionStatus(StrEnum):
    OK = "OK"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
    STALE = "STALE"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"
    TIMEOUT = "TIMEOUT"
    FAILED = "FAILED"


class HardwareProfile(BaseModel):
    cpu_name: str
    cpu_cores: int
    ram_total_gb: float
    ram_available_gb: float
    gpu_name: str | None = None
    cuda_available: bool = False
    execution_mode: str = "CPU"  # CPU | GPU | AUTO
    ollama_installed: bool = False
    ollama_models: list[str] = Field(default_factory=list)


class FeatureSnapshot(BaseModel):
    """Unified M03-M10 feature vector with strict UTC alignment and provenance."""

    snapshot_id: str
    symbol: str
    timeframe: str
    timestamp_utc: datetime
    feature_version: str = "m11-v1.0"
    features: dict[str, float | None] = Field(default_factory=dict)
    missing_features: list[str] = Field(default_factory=list)
    data_quality_score: float = Field(default=1.0, ge=0.0, le=1.0)
    provenance: dict[str, str] = Field(default_factory=dict)


class DataLeakageAudit(BaseModel):
    passed: bool
    train_start_utc: datetime
    train_end_utc: datetime
    val_start_utc: datetime
    val_end_utc: datetime
    test_start_utc: datetime | None = None
    test_end_utc: datetime | None = None
    sample_count: int
    violations: list[str] = Field(default_factory=list)


class RegimePrediction(BaseModel):
    prediction_id: str
    symbol: str
    timeframe: str
    timestamp_utc: datetime
    current_regime: MarketRegimeLabel
    regime_probability: float = Field(ge=0.0, le=1.0)
    alternative_regimes: dict[str, float] = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0)
    feature_evidence: dict[str, float] = Field(default_factory=dict)
    model_version: str
    changepoint_detected: bool = False


class TrendForecast(BaseModel):
    prediction_id: str
    symbol: str
    timeframe: str
    timestamp_utc: datetime
    horizon_bars: int
    bullish_prob: float = Field(ge=0.0, le=1.0)
    bearish_prob: float = Field(ge=0.0, le=1.0)
    neutral_prob: float = Field(ge=0.0, le=1.0)
    expected_return_mean: float | None = None
    expected_return_std: float | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    is_calibrated: bool = False
    model_family: str
    model_version: str
    feature_evidence: dict[str, float] = Field(default_factory=dict)


class VolatilityForecast(BaseModel):
    prediction_id: str
    symbol: str
    timeframe: str
    timestamp_utc: datetime
    horizon_bars: int
    forecast_volatility: float
    lower_interval: float
    upper_interval: float
    volatility_regime: str  # LOW | NORMAL | ELEVATED | EXTREME
    model_family: str  # GARCH(1,1) | EWMA_FALLBACK
    model_version: str


class CalibratedProbabilityReport(BaseModel):
    prediction_id: str
    symbol: str
    timeframe: str
    target_definition: str
    horizon_bars: int
    model_id: str
    calibration_method: str  # ISOTONIC | PLATT_SIGMOID | UNCALIBRATED_INSUFFICIENT_DATA
    raw_prob: float = Field(ge=0.0, le=1.0)
    calibrated_prob: float = Field(ge=0.0, le=1.0)
    brier_score: float | None = None
    log_loss: float | None = None
    ece: float | None = None
    roc_auc: float | None = None
    pr_auc: float | None = None
    sample_count: int
    validation_period: str
    last_trained_utc: datetime


class AnomalyEvent(BaseModel):
    anomaly_id: str
    symbol: str
    timeframe: str
    category: (
        str  # PRICE_SHOCK | VOLATILITY_SPIKE | SPREAD_ANOMALY | VOLUME_ANOMALY | DATA_CORRUPTION
    )
    severity: str  # LOW | MEDIUM | HIGH | CRITICAL
    anomaly_score: float
    is_data_corruption: bool = False
    relevant_features: dict[str, float] = Field(default_factory=dict)
    evidence: str
    model_version: str
    detected_at_utc: datetime


class DriftReport(BaseModel):
    model_id: str
    data_drift_detected: bool
    concept_drift_detected: bool
    prediction_drift_detected: bool
    drift_score: float
    drifted_features: list[str] = Field(default_factory=list)
    severity: str  # NONE | LOW | MEDIUM | HIGH
    challenger_recommended: bool = False
    details: str = ""
    detected_at_utc: datetime


class FeatureContribution(BaseModel):
    feature: str
    value: float
    contribution: float


class ExplainabilityReport(BaseModel):
    prediction_id: str
    model_id: str
    method: str  # SHAP | LIME | LINEAR_FALLBACK
    base_value: float
    output_value: float
    top_positive: list[FeatureContribution] = Field(default_factory=list)
    top_negative: list[FeatureContribution] = Field(default_factory=list)
    global_importance: dict[str, float] = Field(default_factory=dict)
    note: str = "Feature attribution reflects association, not causation."
    generated_at_utc: datetime


class ModelRegistryEntry(BaseModel):
    model_id: str
    name: str
    model_family: str
    version: str
    stage: ModelStage = ModelStage.CHALLENGER
    approval_status: ApprovalStatus = ApprovalStatus.PENDING_HUMAN_APPROVAL
    mlflow_run_id: str | None = None
    artifact_path: str | None = None
    metrics: dict[str, float] = Field(default_factory=dict)
    calibration_metrics: dict[str, float] = Field(default_factory=dict)
    trained_at_utc: datetime
    approved_by_human: bool = False


class RAGDocument(BaseModel):
    document_id: str
    title: str
    doc_type: str  # PDF | TXT | MD | BUILTIN
    source_path: str
    chunk_count: int
    indexed_at_utc: datetime
    content_hash: str


class RAGChunkCitation(BaseModel):
    document_id: str
    document_name: str
    section_ref: str
    text: str
    score: float
    retrieved_at_utc: datetime


class RAGStatus(BaseModel):
    backend: str  # FAISS | NUMPY_COSINE_FALLBACK
    embedding_model: str
    total_documents: int
    total_chunks: int
    last_indexed_utc: datetime | None = None


class AgentRequest(BaseModel):
    symbol: str
    timeframe: str = "M15"
    query: str = ""
    use_llm: bool = False
    timeout_seconds: float = 5.0


class AgentResponse(BaseModel):
    agent_id: str
    agent_name: str
    role: str
    symbol: str
    timeframe: str
    analysis_timestamp_utc: datetime
    data_timestamp_utc: datetime | None = None
    input_references: list[str] = Field(default_factory=list)
    findings: dict[str, Any] = Field(default_factory=dict)
    supporting_evidence: list[str] = Field(default_factory=list)
    conflicting_evidence: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    data_quality: str = "VALID"  # VALID | PARTIAL | STALE | UNAVAILABLE
    limitations: list[str] = Field(default_factory=list)
    model_version: str = "m11-agent-v1.0"
    execution_status: AgentExecutionStatus = AgentExecutionStatus.OK
    duration_ms: float = 0.0
    rag_citations: list[RAGChunkCitation] = Field(default_factory=list)


# Typed specialist output aliases enforcing schema discipline
class MarketAnalysis(AgentResponse):
    pass


class TechnicalAnalysis(AgentResponse):
    pass


class PriceActionAnalysis(AgentResponse):
    pass


class SMCAnalysis(AgentResponse):
    pass


class BuyerSellerAnalysis(AgentResponse):
    pass


class OrderFlowAnalysis(AgentResponse):
    pass


class NewsAnalysis(AgentResponse):
    pass


class MacroAnalysis(AgentResponse):
    pass


class QuantAnalysis(AgentResponse):
    pass


class MLPredictionAnalysis(AgentResponse):
    pass


class StrategySuitability(AgentResponse):
    pass


class RiskObservation(AgentResponse):
    pass


class ExecutionMonitoring(AgentResponse):
    pass


class PortfolioAnalysis(AgentResponse):
    pass


class PerformanceAnalysis(AgentResponse):
    pass


class FinalIntelligenceReport(BaseModel):
    """Consolidated M11 output for M12/M14 consumption (non-executable advisory)."""

    report_id: str
    symbol: str
    timeframe: str
    generated_at_utc: datetime
    contract_version: str = "m11-report-v1.0"
    feature_snapshot: FeatureSnapshot
    regime: RegimePrediction
    trend_forecast: TrendForecast
    volatility_forecast: VolatilityForecast
    calibrated_probability: CalibratedProbabilityReport
    anomalies: list[AnomalyEvent] = Field(default_factory=list)
    drift_status: DriftReport | None = None
    explainability: ExplainabilityReport | None = None
    agent_reports: dict[str, AgentResponse] = Field(default_factory=dict)
    agreements: list[str] = Field(default_factory=list)
    disagreements: list[str] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)
    uncertainty_notes: list[str] = Field(default_factory=list)
    rag_citations: list[RAGChunkCitation] = Field(default_factory=list)
    executable_order: bool = False  # Always False in M11
