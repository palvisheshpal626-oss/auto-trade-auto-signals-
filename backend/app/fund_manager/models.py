"""Pydantic models for the AI Autonomous Fund Manager, Performance Intelligence & Projections."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class FundManagerState(StrEnum):
    INITIALIZING = "INITIALIZING"
    STARTING = "STARTING"
    PREFLIGHT = "PREFLIGHT"
    CONNECTING = "CONNECTING"
    CONNECTING_TO_MT5 = "CONNECTING_TO_MT5"
    INITIALIZING_MARKET_UNIVERSE = "INITIALIZING_MARKET_UNIVERSE"
    INITIALIZING_SCANNER = "INITIALIZING_SCANNER"
    INITIALIZING_HUNTER = "INITIALIZING_HUNTER"
    LOADING_MARKET_DATA = "LOADING_MARKET_DATA"
    RUNNING = "RUNNING"
    SCANNING = "SCANNING"
    ANALYZING = "ANALYZING"
    RANKING_OPPORTUNITIES = "RANKING_OPPORTUNITIES"
    SELECTING_STRATEGIES = "SELECTING_STRATEGIES"
    CALCULATING_RISK = "CALCULATING_RISK"
    RISK_VALIDATION = "RISK_VALIDATION"
    WAITING_FOR_SETUP = "WAITING_FOR_SETUP"
    WAITING_FOR_ELIGIBILITY = "WAITING_FOR_ELIGIBILITY"
    READY_FOR_DEMO = "READY_FOR_DEMO"
    EXECUTING = "EXECUTING"
    VERIFYING_EXECUTION = "VERIFYING_EXECUTION"
    POSITION_MONITORING = "POSITION_MONITORING"
    RECONCILING = "RECONCILING"
    MANAGING_POSITIONS = "MANAGING_POSITIONS"
    PERFORMANCE_EVALUATION = "PERFORMANCE_EVALUATION"
    COOLDOWN = "COOLDOWN"
    MARKET_CLOSED = "MARKET_CLOSED"
    PAUSED = "PAUSED"
    SAFETY_HALT = "SAFETY_HALT"
    STOPPING = "STOPPING"
    RISK_LOCKED = "RISK_LOCKED"
    ERROR = "ERROR"
    STOPPED = "STOPPED"


class RiskProfileName(StrEnum):
    CONSERVATIVE = "CONSERVATIVE"
    BALANCED = "BALANCED"
    AGGRESSIVE = "AGGRESSIVE"
    CUSTOM = "CUSTOM"


class RiskProfileConfig(BaseModel):
    profile: RiskProfileName = RiskProfileName.BALANCED
    risk_per_trade_pct: float = Field(default=0.75, gt=0.05, le=2.5)
    max_open_risk_pct: float = Field(default=3.0, gt=0.1, le=10.0)
    max_open_positions: int = Field(default=5, ge=1, le=20)
    max_daily_drawdown_pct: float = Field(default=3.0, gt=0.2, le=10.0)
    max_correlation_cluster: int = Field(default=2, ge=1, le=5)
    min_opportunity_score: float = Field(default=65.0, ge=40.0, le=95.0)
    min_rr_ratio: float = Field(default=1.5, ge=1.0, le=5.0)
    scan_interval_sec: int = Field(default=60, ge=15, le=3600)
    cooldown_minutes: int = Field(default=30, ge=1, le=240)
    max_hold_minutes: int = Field(default=480, ge=15, le=10080)


class StrategyStatusClass(StrEnum):
    STRONG_VALIDATED = "STRONG_VALIDATED"
    POTENTIAL = "POTENTIAL"
    UNDERPERFORMING = "UNDERPERFORMING"
    TEMPORARILY_UNSUITABLE = "TEMPORARILY_UNSUITABLE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    DISABLED = "DISABLED"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"


class StrategyAllocationItem(BaseModel):
    strategy_id: str
    name: str
    category: str
    enabled: bool = True
    status_class: StrategyStatusClass = StrategyStatusClass.INSUFFICIENT_EVIDENCE
    allocation_weight: float = 0.0
    sample_size: int = 0
    win_rate_pct: float = 0.0
    win_rate_ci_low_pct: float = 0.0
    win_rate_ci_high_pct: float = 0.0
    profit_factor: float = 0.0
    expectancy: float = 0.0
    net_profit: float = 0.0
    max_drawdown_pct: float = 0.0
    avg_r_multiple: float = 0.0
    sharpe_ratio: float = 0.0
    regime_suitability: str = "UNKNOWN"
    spread_sensitivity: str = "MODERATE"
    avg_holding_minutes: float = 0.0


class InternalSignalRecord(BaseModel):
    signal_id: str
    provider_strategy: str
    symbol: str
    category: str = "FOREX"
    direction: str
    entry_price: float
    stop_loss: float
    take_profit_1: float
    suggested_volume: float
    risk_amount_currency: float
    timeframe: str
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    expires_at_utc: str = ""
    invalidation_price: float | None = None
    analysis_summary: str = ""
    consumer_status: str = "PENDING"  # PENDING | VALIDATED | EXECUTED | REJECTED | EXPIRED
    consumer_reason: str = ""
    broker_order_ticket: int | None = None
    position_ticket: int | None = None


class PerformanceFilter(BaseModel):
    period: str = "all"  # today | 7d | 30d | 90d | all | custom
    start_date: str | None = None
    end_date: str | None = None
    category: str | None = None
    symbol: str | None = None
    timeframe: str | None = None
    strategy: str | None = None
    regime: str | None = None
    account_mode: str = "MT5_DEMO"


class StrategyPerformanceRow(BaseModel):
    strategy_id: str
    total_trades: int
    win_rate_pct: float
    win_rate_ci_low_pct: float
    win_rate_ci_high_pct: float
    net_profit: float
    profit_factor: float
    expectancy: float
    max_drawdown_pct: float
    avg_r_multiple: float
    sharpe_ratio: float
    status_class: StrategyStatusClass
    sample_size: int


class PerformanceIntelligenceReport(BaseModel):
    account_mode: str
    currency: str = "USD"
    filters: dict[str, Any] = Field(default_factory=dict)
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    breakeven_trades: int = 0
    win_rate_pct: float = 0.0
    win_rate_ci_95: tuple[float, float] = (0.0, 0.0)
    loss_rate_pct: float = 0.0
    gross_profit: float = 0.0
    gross_loss: float = 0.0
    net_profit: float = 0.0
    net_return_pct: float = 0.0
    unrealized_pnl: float = 0.0
    profit_factor: float = 0.0
    expectancy: float = 0.0
    average_win: float = 0.0
    average_loss: float = 0.0
    average_r_multiple: float = 0.0
    max_drawdown_pct: float = 0.0
    current_drawdown_pct: float = 0.0
    recovery_factor: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    consecutive_wins: int = 0
    consecutive_losses: int = 0
    avg_holding_minutes: float = 0.0
    largest_win: float = 0.0
    largest_loss: float = 0.0
    total_commission: float = 0.0
    total_swap: float = 0.0
    total_spread_cost: float = 0.0
    total_slippage_cost: float = 0.0
    sample_reliable: bool = False
    minimum_reliable_sample: int = 30
    strategy_comparison: list[StrategyPerformanceRow] = Field(default_factory=list)
    equity_curve: list[dict[str, Any]] = Field(default_factory=list)
    daily_pnl: list[dict[str, Any]] = Field(default_factory=list)
    regime_breakdown: list[dict[str, Any]] = Field(default_factory=list)
    session_breakdown: list[dict[str, Any]] = Field(default_factory=list)
    generated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class ProjectionRequest(BaseModel):
    initial_capital: float = Field(default=10000.0, gt=0.0)
    account_currency: str = "USD"
    expected_monthly_return_pct: float = Field(default=2.5, ge=-50.0, le=50.0)
    expected_win_rate_pct: float = Field(default=52.0, ge=1.0, le=99.0)
    average_win_amount: float = Field(default=150.0, gt=0.0)
    average_loss_amount: float = Field(default=100.0, gt=0.0)
    expected_trades_per_month: int = Field(default=25, ge=1, le=500)
    max_drawdown_assumption_pct: float = Field(default=10.0, ge=1.0, le=90.0)
    cost_per_trade: float = Field(default=3.0, ge=0.0)
    compounding: bool = True
    use_historical_if_sufficient: bool = True
    account_mode: str = "MT5_DEMO"


class ProjectionHorizonPoint(BaseModel):
    months: int
    starting_capital: float
    estimated_gross_profit: float
    estimated_costs: float
    estimated_net_profit: float
    estimated_ending_capital: float
    drawdown_sensitivity_pct: float


class ProjectionScenario(BaseModel):
    name: str  # Conservative | Base | Optimistic
    assumptions: str
    horizons: list[ProjectionHorizonPoint] = Field(default_factory=list)


class MonteCarloSummary(BaseModel):
    simulations: int = 500
    horizon_months: int = 12
    data_basis: str = "HYPOTHETICAL_ASSUMPTIONS"
    median_ending_capital: float = 0.0
    p10_ending_capital: float = 0.0
    p90_ending_capital: float = 0.0
    prob_dd_5pct: float = 0.0
    prob_dd_10pct: float = 0.0
    prob_dd_20pct: float = 0.0
    limitations: list[str] = Field(default_factory=list)


class ProjectionResponse(BaseModel):
    is_hypothetical: bool = True
    data_basis_note: str
    currency: str = "USD"
    scenarios: list[ProjectionScenario] = Field(default_factory=list)
    monte_carlo: MonteCarloSummary
    disclaimer: str = (
        "Hypothetical simulation only. Past or assumed returns do not guarantee future results; "
        "market regimes, spreads, slippage, and losing streaks vary."
    )


class LiveReadinessCheckItem(BaseModel):
    id: str
    label: str
    passed: bool
    detail: str


class LiveReadinessReport(BaseModel):
    live_enabled: bool = False
    ready_for_live: bool = False
    account_mode: str = "MT5_DEMO"
    checks: list[LiveReadinessCheckItem] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)


class FundManagerDecisionRecord(BaseModel):
    decision_id: str
    timestamp_utc: str
    state: FundManagerState
    action: str
    symbol: str | None = None
    strategy_id: str | None = None
    detail: str


class FundManagerOverview(BaseModel):
    state: FundManagerState = FundManagerState.STOPPED
    auto_enabled: bool = False
    paused: bool = False
    account_mode: str = "MT5_DEMO"
    live_enabled: bool = False
    balance: float = 0.0
    equity: float = 0.0
    free_margin: float = 0.0
    used_margin: float = 0.0
    currency: str = "USD"
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    today_pnl: float = 0.0
    overall_return_pct: float = 0.0
    current_drawdown_pct: float = 0.0
    open_positions_count: int = 0
    active_strategies_count: int = 0
    current_portfolio_risk_usd: float = 0.0
    current_regime: str = "UNKNOWN"
    last_scan_utc: str | None = None
    last_successful_trade_utc: str | None = None
    next_scan_utc: str | None = None
    cycles_completed: int = 0
    scans_completed: int = 0
    signals_generated: int = 0
    signals_rejected: int = 0
    orders_requested: int = 0
    orders_accepted: int = 0
    orders_rejected: int = 0
    risk_profile: RiskProfileConfig = Field(default_factory=RiskProfileConfig)
    best_opportunity: dict[str, Any] | None = None
    open_positions: list[dict[str, Any]] = Field(default_factory=list)
    recent_executions: list[dict[str, Any]] = Field(default_factory=list)
    recent_decisions: list[FundManagerDecisionRecord] = Field(default_factory=list)
    trade_management_actions: list[dict[str, Any]] = Field(default_factory=list)
    diagnostics: dict[str, Any] = Field(default_factory=dict)
