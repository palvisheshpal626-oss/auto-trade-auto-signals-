"""Pydantic models for the Global Best Trade Opportunity Engine."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class SignalClassification(StrEnum):
    STRONG_BUY = "STRONG BUY"
    BUY = "BUY"
    WEAK_BUY = "WEAK BUY"
    WAIT = "WAIT"
    WEAK_SELL = "WEAK SELL"
    SELL = "SELL"
    STRONG_SELL = "STRONG SELL"
    NO_TRADE = "NO TRADE"


class SignalLifecycleState(StrEnum):
    ACTIVE = "ACTIVE"
    ENTRY_REACHED = "ENTRY_REACHED"
    ENTRY_MISSED = "ENTRY_MISSED"
    TP1_HIT = "TP1_HIT"
    TP2_HIT = "TP2_HIT"
    SL_HIT = "SL_HIT"
    INVALIDATED = "INVALIDATED"
    EXPIRED = "EXPIRED"
    SUPERSEDED = "SUPERSEDED"


class ScoringWeights(BaseModel):
    mtf_alignment: float = 0.22
    strategy_robustness: float = 0.20
    structure_smc: float = 0.15
    momentum_indicators: float = 0.15
    spread_liquidity: float = 0.10
    risk_reward: float = 0.10
    news_macro_safety: float = 0.04
    freshness: float = 0.04


class TimeframeAnalysis(BaseModel):
    timeframe: str
    available: bool
    direction: str = "NEUTRAL"  # BULLISH | BEARISH | NEUTRAL
    ema_aligned: bool = False
    rsi: float | None = None
    macd_hist: float | None = None
    atr: float | None = None
    close: float | None = None


class OpportunityCandidate(BaseModel):
    rank: int | None = None
    symbol: str
    category: str
    direction: str  # BUY | SELL | WAIT
    signal_class: SignalClassification
    timeframe: str
    score: float  # Calibrated technical/strategy score (0-100), NOT win probability
    mtf_alignment: list[str] = Field(default_factory=list)
    timeframe_details: list[TimeframeAnalysis] = Field(default_factory=list)
    selected_strategy: str
    strategy_metrics: dict[str, Any] = Field(default_factory=dict)
    strategy_contributions: list[dict[str, Any]] = Field(default_factory=list)
    analyzer_contributions: list[dict[str, Any]] = Field(default_factory=list)
    entry_price: float | None = None
    entry_zone_low: float | None = None
    entry_zone_high: float | None = None
    stop_loss: float | None = None
    take_profit_1: float | None = None
    take_profit_2: float | None = None
    take_profit_3: float | None = None
    risk_reward: float | None = None
    position_size_lots: float | None = None
    risk_amount_currency: float | None = None
    reward_amount_currency: float | None = None
    reward_tp1: float | None = None
    reward_tp2: float | None = None
    reward_tp3: float | None = None
    expected_net_value: float | None = None
    probability_note: str = "score_is_ranking_not_win_probability"
    estimated_margin: float | None = None
    free_margin: float | None = None
    total_exposure: float | None = None
    account_currency: str = "USD"
    market_session: str = "UNKNOWN"
    market_status: str = "OPEN"
    regime: str = "UNKNOWN"
    trend_direction: str = "NEUTRAL"
    ta_confirmation: str = "UNAVAILABLE"
    pa_confirmation: str = "UNAVAILABLE"
    smc_confirmation: str = "UNAVAILABLE"
    order_flow_confirmation: str = "UNAVAILABLE"
    news_macro_impact: str = "CLEAR"
    m18_status: str = "PENDING"
    m18_reasons: list[str] = Field(default_factory=list)
    mtf_consensus: dict[str, Any] = Field(default_factory=dict)
    spread_points: float | None = None
    signal_freshness_sec: float = 0.0
    entry_quality: str = "UNAVAILABLE"
    reasons: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    invalidation_price: float | None = None
    invalidation_reason: str = ""
    ai_specialists_summary: dict[str, Any] = Field(default_factory=dict)
    quant_intelligence: dict[str, Any] = Field(default_factory=dict)
    chart_intelligence_snapshot: dict[str, Any] = Field(default_factory=dict)
    hunter_status: str = "RAW_OPPORTUNITY"  # RAW_OPPORTUNITY | HUNTER_ANALYZING | HUNTER_QUALIFIED | HUNTER_REJECTED | HUNTER_ABSTAINED | READY_FOR_DEMO | EXECUTED
    hunter_evaluation: dict[str, Any] = Field(default_factory=dict)
    data_source: str = "MT5 Broker Terminal"
    signal_timestamp_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))
    rejected: bool = False
    rejection_reasons: list[str] = Field(default_factory=list)
    # Phase 18.1: Authoritative multi-market identity & qualification fields (backward compatible)
    signal_id: str | None = None
    provider: str = "mt5_broker_terminal"
    provider_label: str = "MT5"
    market: str = "FOREX"
    exchange: str = "MetaQuotes-Demo"
    contract_type: str | None = None
    source_mode: str = "MT5_DEMO"
    adapter_capability: str = "DEMO_EXECUTABLE"
    qualification_status: str = "RESEARCH_CANDIDATE"  # RESEARCH_CANDIDATE | SHADOW_SIGNAL | QUALIFIED_OPPORTUNITY | REJECTED_CANDIDATE | EXPIRED_SIGNAL | RESOLVED_SIGNAL
    qualification_reasons: list[str] = Field(default_factory=list)
    execution_eligible: bool = False
    lifecycle_state: str | None = None
    outcome: str | None = None
    strategy_version: str | None = None
    expiry_timestamp_utc: str | None = None
    current_price: float | None = None
    mark_price: float | None = None
    bid: float | None = None
    ask: float | None = None
    spread_bps: float | None = None
    market_data_timestamp_utc: str | None = None
    data_state: str | None = None
    estimated_fee_bps: float | None = None
    estimated_slippage_bps: float | None = None
    estimated_funding_bps: float | None = None
    estimated_total_cost_bps: float | None = None
    estimated_total_cost_r: float | None = None
    expected_net_value_r: float | None = None
    strategy_validation_status: str | None = None
    historical_observed_win_rate_pct: float | None = None
    resolved_sample_size: int | None = None
    win_rate_ci_95_low: float | None = None
    win_rate_ci_95_high: float | None = None
    calibrated_probability: float | None = None
    calibration_status: str | None = None
    calibration_reason: str | None = None
    calibration_model_version: str | None = None
    calibration_sample_size: int | None = None
    rank_breakdown: dict[str, float] = Field(default_factory=dict)
    opposing_signal_ids: list[str] = Field(default_factory=list)


class TrackedSignalRecord(BaseModel):
    signal_id: str
    symbol: str
    category: str
    direction: str
    signal_class: SignalClassification
    strategy: str
    timeframe: str
    entry_price: float
    stop_loss: float
    take_profit_1: float
    take_profit_2: float
    risk_reward: float
    score: float
    generated_at_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))
    lifecycle_state: SignalLifecycleState = SignalLifecycleState.ACTIVE
    entry_reached: bool = False
    mfe_points: float = 0.0
    mae_points: float = 0.0
    outcome: str = "OPEN"  # OPEN | WIN | LOSS | INVALIDATED | EXPIRED
    pnl_r_multiple: float = 0.0
    executed: bool = False
    last_checked_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))


class GlobalScanResult(BaseModel):
    scan_id: str
    timestamp_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))
    completed_at_utc: datetime | None = None
    total_discovered: int
    total_scanned: int
    eligible_count: int
    rejected_count: int
    failed_count: int = 0
    best_opportunity: OpportunityCandidate | None = None
    second_best: OpportunityCandidate | None = None
    third_best: OpportunityCandidate | None = None
    no_trade_reason: str | None = None
    ranked_opportunities: list[OpportunityCandidate] = Field(default_factory=list)
    rejected_candidates: list[OpportunityCandidate] = Field(default_factory=list)
    weights: ScoringWeights = Field(default_factory=ScoringWeights)
    # Phase 18.1: Strict qualification separation & multi-market filter metadata
    market_filter: str = "ALL"
    qualified_count: int = 0
    research_candidates: list[OpportunityCandidate] = Field(default_factory=list)
    shadow_signals: list[OpportunityCandidate] = Field(default_factory=list)
    expired_signals_count: int = 0
    resolved_signals_count: int = 0
    market_diagnostics: dict[str, Any] = Field(default_factory=dict)
