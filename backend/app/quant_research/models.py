"""Pydantic models for Quant Research, Edge Discovery, Purged CV, Portfolio Opt & Risk-of-Ruin."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field


class EdgeDiscoveryRequest(BaseModel):
    symbols: list[str] = Field(default_factory=lambda: ["EURUSD", "GBPUSD", "USDJPY"])
    timeframes: list[str] = Field(default_factory=lambda: ["M15", "H1"])
    strategy_ids: list[str] = Field(default_factory=lambda: ["TF_01", "MR_01", "BR_01"])
    bars_count: int = Field(default=300, ge=120, le=2000)
    min_sample_size: int = Field(default=15, ge=5, le=200)
    min_profit_factor: float = Field(default=1.15, ge=1.0, le=5.0)
    spread_stress_mult: float = Field(default=1.5, ge=1.0, le=3.0)


class EdgeCandidateRecord(BaseModel):
    edge_id: str
    symbol: str
    timeframe: str
    strategy_id: str
    regime_context: str = "ALL"
    session_context: str = "ALL"
    total_trades: int
    win_rate_pct: float
    win_rate_ci_95: tuple[float, float]
    net_expectancy: float
    profit_factor: float
    max_drawdown_pct: float
    stressed_net_expectancy: float
    cost_sensitivity_pct: float
    validation_status: str  # CANDIDATE_VALIDATED | REJECTED_*
    rejection_reason: str = ""
    leakage_checked: bool = True
    data_source: str = "MT5_HISTORICAL_BARS"
    discovered_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class EdgeDiscoveryReport(BaseModel):
    total_tested: int
    validated_count: int
    rejected_count: int
    candidates: list[EdgeCandidateRecord] = Field(default_factory=list)
    unavailable_datasets: list[str] = Field(default_factory=list)
    note: str = (
        "Historical edge candidates are research estimates, not guarantees of future performance."
    )


class PurgedCVRequest(BaseModel):
    symbol: str = "EURUSD"
    timeframe: str = "H1"
    strategy_id: str = "TF_01"
    folds: int = Field(default=4, ge=2, le=8)
    embargo_bars: int = Field(default=10, ge=1, le=100)
    bars_count: int = Field(default=400, ge=150, le=20000)


class PurgedCVFoldResult(BaseModel):
    fold: int
    train_bars: int
    embargo_bars: int
    test_bars: int
    oos_trades: int
    oos_win_rate_pct: float
    oos_net_pnl: float
    oos_profit_factor: float
    oos_max_dd_pct: float


class PurgedCVValidationReport(BaseModel):
    validation_id: str
    symbol: str
    timeframe: str
    strategy_id: str
    strategy_version: str = "1.0.0"
    data_source: str = "MT5_HISTORICAL_BARS"
    folds: list[PurgedCVFoldResult] = Field(default_factory=list)
    cost_stress_results: list[dict[str, Any]] = Field(default_factory=list)
    overall_oos_trades: int = 0
    overall_oos_expectancy: float = 0.0
    overall_oos_pf: float = 0.0
    passed_validation: bool = False
    rejection_reasons: list[str] = Field(default_factory=list)
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class StrategyCorrelationEntry(BaseModel):
    strategy_a: str
    strategy_b: str
    correlation: float


class PortfolioAllocationWeight(BaseModel):
    strategy_id: str
    allocation_method: str
    raw_weight: float
    capped_weight: float
    risk_contribution_pct: float
    expectancy: float
    max_drawdown_pct: float
    avg_correlation: float


class PortfolioOptimizationReport(BaseModel):
    allocation_method: str = "CAPPED_EQUAL_RISK"
    strategies_evaluated: int = 0
    weights: list[PortfolioAllocationWeight] = Field(default_factory=list)
    correlation_pairs: list[StrategyCorrelationEntry] = Field(default_factory=list)
    concentration_warnings: list[str] = Field(default_factory=list)
    data_basis: str = "M15_BACKTEST_AND_MT5_DEMO"


class ExecutionIntelligenceReport(BaseModel):
    account_mode: str = "MT5_DEMO"
    total_orders_analyzed: int = 0
    avg_slippage_points: float = 0.0
    max_slippage_points: float = 0.0
    rejection_rate_pct: float = 0.0
    partial_fill_count: int = 0
    symbol_stats: list[dict[str, Any]] = Field(default_factory=list)
    filling_mode_distribution: dict[str, int] = Field(default_factory=dict)
    session_slippage: list[dict[str, Any]] = Field(default_factory=list)


class RiskOfRuinRequest(BaseModel):
    initial_capital: float = Field(default=10000.0, gt=0.0)
    risk_per_trade_pct: float = Field(default=1.0, gt=0.05, le=10.0)
    simulations: int = Field(default=1000, ge=100, le=5000)
    trades_horizon: int = Field(default=200, ge=20, le=2000)
    seed: int = 42
    correlation_shock_mult: float = Field(default=1.5, ge=1.0, le=3.0)
    account_mode: str = "MT5_DEMO"


class RiskOfRuinReport(BaseModel):
    seed: int
    simulations: int
    trades_horizon: int
    data_basis: str
    prob_dd_5pct: float
    prob_dd_10pct: float
    prob_dd_20pct: float
    prob_ruin_30pct: float
    expected_max_losing_streak: float
    median_recovery_trades: float
    shocked_prob_dd_20pct: float
    limitations: list[str] = Field(default_factory=list)


class StrategyDriftItem(BaseModel):
    strategy_id: str
    sample_size: int
    recent_expectancy: float
    baseline_expectancy: float
    recent_losing_streak: int
    drift_status: str  # HEALTHY | WARNING | SUSPENDED
    suspended: bool = False
    reason: str = ""


class DriftMonitoringReport(BaseModel):
    monitored_count: int = 0
    suspended_strategies: list[str] = Field(default_factory=list)
    items: list[StrategyDriftItem] = Field(default_factory=list)


class ShadowTournamentEntry(BaseModel):
    rank: int
    strategy_id: str
    symbol: str
    timeframe: str
    trades: int
    win_rate_pct: float
    net_expectancy: float
    profit_factor: float
    max_drawdown_pct: float
    cost_sensitivity_pct: float
    eligible_for_demo_promotion: bool
    reason: str


class ShadowTournamentReport(BaseModel):
    tournament_id: str
    symbol: str
    timeframe: str
    bars_used: int
    cost_model: str
    entries: list[ShadowTournamentEntry] = Field(default_factory=list)
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class AdaptiveSizingRequest(BaseModel):
    symbol: str = "EURUSD"
    direction: str = "BUY"
    entry_price: float = Field(gt=0.0)
    stop_loss: float = Field(gt=0.0)
    win_rate_estimate: float = Field(default=0.50, gt=0.05, lt=0.95)
    reward_risk_ratio: float = Field(default=1.8, gt=0.1, le=20.0)
    model_uncertainty: float = Field(default=0.3, ge=0.0, le=1.0)
    max_risk_pct: float = Field(default=1.0, gt=0.05, le=2.5)


class AdaptiveSizingResult(BaseModel):
    approved: bool
    symbol: str
    recommended_lots: float = 0.0
    monetary_risk_usd: float = 0.0
    effective_risk_pct: float = 0.0
    fractional_kelly_pct: float = 0.0
    volatility_scalar: float = 1.0
    uncertainty_scalar: float = 1.0
    reason: str = ""


class TradeAttributionItem(BaseModel):
    trade_id: str
    symbol: str
    strategy_id: str
    direction: str
    regime: str
    session: str
    net_pnl: float
    execution_cost_total: float
    timing_efficiency_pct: float
    attribution_summary: str
