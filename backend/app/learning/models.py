"""Pydantic v2 contracts for M21 Self-Learning & Champion/Challenger Governance."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class ModelRoleStatus(StrEnum):
    CHAMPION = "CHAMPION"
    CHALLENGER = "CHALLENGER"
    ARCHIVED = "ARCHIVED"
    ROLLED_BACK = "ROLLED_BACK"


class PostTradeEvaluation(BaseModel):
    eval_id: str
    trade_id: str
    strategy_id: str
    symbol: str
    direction: str
    net_pnl: float
    outcome: str  # WIN | LOSS | BREAKEVEN
    holding_seconds: float
    regime_note: str = "POST_TRADE_EVALUATED"
    evaluated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class DriftReport(BaseModel):
    drift_id: str
    drift_detected: bool
    baseline_win_rate: float
    recent_win_rate: float
    ks_statistic: float
    p_value: float
    recommendation: str
    checked_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class ModelCandidateRecord(BaseModel):
    model_id: str
    model_name: str
    version: str
    role: ModelRoleStatus = ModelRoleStatus.CHALLENGER
    oos_expectancy: float = 0.0
    oos_sharpe: float = 0.0
    max_drawdown_pct: float = 0.0
    profit_factor: float = 0.0
    sample_trades: int = 0
    drift_detected: bool = False
    human_approved: bool = False
    mlflow_run_id: str | None = None
    notes: list[str] = Field(default_factory=list)
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class RollbackRecord(BaseModel):
    rollback_id: str
    from_model_id: str
    to_model_id: str
    reason: str
    approved_by: str = "OPERATOR"
    rolled_back_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class RegisterCandidatePayload(BaseModel):
    model_name: str
    version: str
    oos_expectancy: float = 0.0
    oos_sharpe: float = 0.0
    max_drawdown_pct: float = 0.0
    profit_factor: float = 0.0
    sample_trades: int = 0
    notes: list[str] = Field(default_factory=list)


class GovernanceActionPayload(BaseModel):
    model_id: str
    confirm: bool = False
    reason: str = "Manual governance action"
    operator: str = "OPERATOR"


class TradeIntelligenceRecord(BaseModel):
    trade_id: str
    campaign_id: str | None = None
    symbol: str
    market: str = "FOREX"
    timeframe: str = "M15"
    strategy_id: str
    strategy_version: str = "1.0.0"
    direction: str
    entry_price: float = 0.0
    exit_price: float = 0.0
    initial_sl: float | None = None
    tp: float | None = None
    net_pnl: float = 0.0
    gross_pnl: float = 0.0
    commission: float = 0.0
    swap: float = 0.0
    fees: float = 0.0
    r_multiple: float | None = None
    holding_seconds: float = 0.0
    entry_regime: str = "UNKNOWN"
    entry_volatility: float = 0.0
    entry_spread: float = 0.0
    model_version: str = "baseline"
    predicted_probability: float | None = None
    calibrated_probability: float | None = None
    outcome: str = "BREAKEVEN"  # WIN | LOSS | BREAKEVEN
    reconciliation_status: str = "LOCAL_ONLY"
    closed_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class ShadowOpportunityRecord(BaseModel):
    shadow_id: str
    candidate_id: str
    symbol: str
    timeframe: str = "M15"
    strategy_id: str
    direction: str
    signal_timestamp_utc: str
    entry_price: float
    hypothetical_sl: float
    hypothetical_tp: float
    regime: str = "UNKNOWN"
    raw_probability: float | None = None
    calibrated_probability: float | None = None
    rejection_stage: str = "HUNTER_GATE"
    rejection_reason: str = ""
    spread_points: float = 0.0
    volatility: float = 0.0
    hypothetical_outcome: str = "PENDING"  # PENDING | WIN | LOSS | AMBIGUOUS
    hypothetical_net_r: float | None = None
    evaluated_at_utc: str | None = None
    is_shadow: bool = True


class StrategyIntelligenceProfile(BaseModel):
    strategy_id: str
    actual_trades: int = 0
    wins: int = 0
    losses: int = 0
    breakeven: int = 0
    win_rate_pct: float | None = None
    non_breakeven_win_rate_pct: float | None = None
    breakeven_rate_pct: float | None = None
    net_expectancy: float = 0.0
    profit_factor: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    max_drawdown_pct: float = 0.0
    consecutive_losses: int = 0
    avg_r_multiple: float | None = None
    shadow_observations: int = 0
    shadow_win_rate_pct: float | None = None
    evidence_quality: str = "INSUFFICIENT_EVIDENCE"  # RELIABLE | SMALL_SAMPLE | INSUFFICIENT_EVIDENCE
    status: str = "SHADOW_ONLY"  # STRONG | WEAK | DEGRADING | SHADOW_ONLY


class LearningEventRecord(BaseModel):
    event_id: str
    event_type: str  # TRADE_LEARNED | MODEL_UPDATED | EXPERIMENT_COMPLETED | CHALLENGER_REJECTED | CHALLENGER_PROMOTED | DRIFT_DETECTED | MODEL_ROLLBACK | SHADOW_RECORDED
    symbol: str | None = None
    strategy_id: str | None = None
    message: str
    details: dict[str, object] = Field(default_factory=dict)
    timestamp_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class OptimizationJobRecord(BaseModel):
    job_id: str
    strategy_id: str
    symbol: str = "EURUSD"
    timeframe: str = "M15"
    status: str = "QUEUED"  # QUEUED | RUNNING | PAUSED | CANCELLED | COMPLETED | FAILED
    current_trial: int = 0
    total_trials: int = 12
    best_params: dict[str, object] = Field(default_factory=dict)
    best_score: float | None = None
    oos_expectancy: float | None = None
    oos_win_rate_pct: float | None = None
    oos_profit_factor: float | None = None
    sample_trades: int = 0
    mlflow_run_id: str | None = None
    mlflow_status: str = "PENDING"  # PENDING | RECORDED | FAILED
    mlflow_error: str | None = None
    rejection_reason: str | None = None
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
