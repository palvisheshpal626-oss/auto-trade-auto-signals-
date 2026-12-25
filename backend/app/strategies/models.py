"""Typed Pydantic v2 Contracts for M12 Strategy Library, M13 Selector & M14 Voting."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class StrategyCategory(StrEnum):
    TREND_FOLLOWING = "TREND_FOLLOWING"
    SCALPING = "SCALPING"
    BREAKOUT = "BREAKOUT"
    REVERSAL = "REVERSAL"
    SMART_MONEY_CONCEPTS = "SMART_MONEY_CONCEPTS"
    MOMENTUM = "MOMENTUM"
    MEAN_REVERSION = "MEAN_REVERSION"
    VOLUME_ORDER_FLOW = "VOLUME_ORDER_FLOW"
    FIBONACCI = "FIBONACCI"
    VOLATILITY_REGIME = "VOLATILITY_REGIME"
    QUANTITATIVE_STATISTICAL = "QUANTITATIVE_STATISTICAL"
    NEWS_EVENT = "NEWS_EVENT"
    AI_ML = "AI_ML"
    HYBRID_COMBINATION = "HYBRID_COMBINATION"


class StrategyValidationStatus(StrEnum):
    DEVELOPMENT = "DEVELOPMENT"
    IMPLEMENTED = "IMPLEMENTED"
    UNTESTED = "UNTESTED"
    BACKTESTED = "BACKTESTED"
    OUT_OF_SAMPLE_VALIDATED = "OUT_OF_SAMPLE_VALIDATED"
    PAPER_TRADING = "PAPER_TRADING"
    LIVE_APPROVED = "LIVE_APPROVED"
    DISABLED = "DISABLED"
    REJECTED = "REJECTED"


class SignalDirection(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"
    NO_TRADE = "NO_TRADE"


class StrategyMetadata(BaseModel):
    strategy_id: str
    strategy_name: str
    category: StrategyCategory
    description: str
    strategy_version: str = "1.0.0"
    author: str = "AITS Quant Engine"
    hypothesis: str
    supported_asset_classes: list[str] = Field(default_factory=lambda: ["FOREX", "CRYPTO"])
    supported_symbols: list[str] = Field(default_factory=list)
    supported_timeframes: list[str] = Field(default_factory=lambda: ["M5", "M15", "H1", "H4", "D1"])
    required_features: list[str] = Field(default_factory=list)
    required_data_sources: list[str] = Field(default_factory=lambda: ["M01_OHLCV"])
    supported_market_regimes: list[str] = Field(default_factory=list)
    default_parameters: dict[str, Any] = Field(default_factory=dict)
    parameters: dict[str, Any] = Field(default_factory=dict)
    entry_conditions: str
    exit_conditions: str
    stop_loss_logic: str
    take_profit_logic: str
    trailing_stop_logic: str = "ATR_TRAILING_1.5X"
    break_even_logic: str = "MOVE_TO_ENTRY_AT_1R"
    partial_close_logic: str = "CLOSE_50PCT_AT_1_5R"
    maximum_holding_period_bars: int = 96
    enabled: bool = True
    strategy_status: StrategyValidationStatus = StrategyValidationStatus.IMPLEMENTED
    validation_status: StrategyValidationStatus = StrategyValidationStatus.UNTESTED
    backtest_status: str = "NOT_RUN"
    paper_trading_status: str = "NOT_RUN"
    live_eligible: bool = False
    implementation_type: str = "DISTINCT"  # DISTINCT | SHARED_TEMPLATE
    metrics: dict[str, float | None] = Field(default_factory=dict)
    config_version: int = 1
    last_error: str | None = None


class StrategyConfigUpdate(BaseModel):
    enabled: bool | None = None
    parameters: dict[str, Any] | None = None
    supported_symbols: list[str] | None = None
    supported_timeframes: list[str] | None = None
    supported_market_regimes: list[str] | None = None
    restore_defaults: bool = False


class StrategySignal(BaseModel):
    signal_id: str
    strategy_id: str
    strategy_name: str
    strategy_version: str
    category: StrategyCategory
    symbol: str
    timeframe: str
    direction: SignalDirection
    strength: float = Field(default=0.0, ge=0.0, le=1.0)
    entry_reference: float | None = None
    stop_loss_reference: float | None = None
    take_profit_reference: float | None = None
    exit_triggered: bool = False
    trailing_stop_config: dict[str, Any] = Field(default_factory=dict)
    break_even_config: dict[str, Any] = Field(default_factory=dict)
    partial_close_config: dict[str, Any] = Field(default_factory=dict)
    signal_timestamp_utc: datetime
    data_timestamp_utc: datetime
    supporting_evidence: list[str] = Field(default_factory=list)
    conflicting_evidence: list[str] = Field(default_factory=list)
    data_provenance: str = "M01_M03_M11"
    validation_status: str = "VALID"  # VALID | REJECTED | DATA_UNAVAILABLE
    rejection_reasons: list[str] = Field(default_factory=list)


class SelectorDecision(BaseModel):
    strategy_id: str
    strategy_name: str
    category: StrategyCategory
    selected: bool
    suitability_score: float = Field(ge=0.0, le=1.0)
    regime_compatible: bool
    validation_status: StrategyValidationStatus
    live_eligible: bool
    reason: str


class SelectorReport(BaseModel):
    symbol: str
    timeframe: str
    timestamp_utc: datetime
    current_regime: str
    regime_probability: float
    regime_confidence: float
    volatility_regime: str
    compatible_categories: list[StrategyCategory]
    selected_count: int
    rejected_count: int
    decisions: list[SelectorDecision] = Field(default_factory=list)


class VotingWeightConfig(BaseModel):
    version: str = "voting-v1.0"
    w_oos_expectancy: float = 0.20
    w_regime_fit: float = 0.20
    w_timeframe_confluence: float = 0.10
    w_signal_strength: float = 0.15
    w_data_quality: float = 0.10
    w_order_flow: float = 0.10
    w_technical: float = 0.10
    w_calibration: float = 0.05
    min_consensus_threshold: float = 0.25


class StrategyVoteContribution(BaseModel):
    strategy_id: str
    category: StrategyCategory
    direction: SignalDirection
    raw_strength: float
    regime_fit: float
    correlation_penalty: float
    effective_weight: float
    weighted_contribution: float
    explanation: str


class VotingResult(BaseModel):
    voting_id: str
    symbol: str
    timeframe: str
    timestamp_utc: datetime
    direction: SignalDirection
    buy_score: float
    sell_score: float
    hold_score: float
    eligible_strategy_count: int
    buy_count: int
    sell_count: int
    hold_count: int
    regime: str
    regime_fit: float
    correlation_adjusted_consensus: float
    correlation_status: str  # COMPUTED | INSUFFICIENT_DATA
    contributions: list[StrategyVoteContribution] = Field(default_factory=list)
    conflicting_signals: list[str] = Field(default_factory=list)
    supporting_strategies: list[str] = Field(default_factory=list)
    rejected_strategies: list[str] = Field(default_factory=list)
    data_quality: float
    confidence: float | None = None
    no_trade_reasons: list[str] = Field(default_factory=list)
    decision_explanation: str


class TradeIntent(BaseModel):
    """Strict M14 output contract for future M18 Independent Risk Engine."""

    intent_id: str
    symbol: str
    asset_class: str
    timeframe: str
    direction: SignalDirection
    strategy_ids: list[str] = Field(default_factory=list)
    strategy_versions: dict[str, str] = Field(default_factory=dict)
    strategy_categories: list[StrategyCategory] = Field(default_factory=list)
    entry_reference: float | None = None
    stop_loss_reference: float | None = None
    take_profit_reference: float | None = None
    trailing_stop_configuration: dict[str, Any] = Field(default_factory=dict)
    break_even_configuration: dict[str, Any] = Field(default_factory=dict)
    partial_close_configuration: dict[str, Any] = Field(default_factory=dict)
    weighted_buy_score: float
    weighted_sell_score: float
    weighted_hold_score: float
    regime: str
    regime_probability: float
    timeframe_confluence: float
    order_flow_confirmation: dict[str, Any] = Field(default_factory=dict)
    ai_model_context: dict[str, Any] = Field(default_factory=dict)
    signal_timestamp_utc: datetime
    data_timestamp_utc: datetime
    expiration_timestamp_utc: datetime
    validation_status: str  # VALID | NO_TRADE | REJECTED | DATA_UNAVAILABLE
    supporting_evidence: list[str] = Field(default_factory=list)
    conflicting_evidence: list[str] = Field(default_factory=list)
    data_quality: float
    rejection_reasons: list[str] = Field(default_factory=list)
    decision_explanation: str
    requires_m18_risk_approval: bool = True
