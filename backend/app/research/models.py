"""Pydantic contracts for M15 Advanced Backtesting Lab."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class BacktestStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    INCOMPLETE = "INCOMPLETE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class SlippageScenario(StrEnum):
    NORMAL = "NORMAL"
    ELEVATED = "ELEVATED"
    SEVERE = "SEVERE"


class DirectionMode(StrEnum):
    LONG_ONLY = "LONG_ONLY"
    SHORT_ONLY = "SHORT_ONLY"
    LONG_SHORT = "LONG_SHORT"


class CostSource(StrEnum):
    BROKER_SPEC = "BROKER_SPEC"
    ESTIMATED = "ESTIMATED"


class ValidationVerdict(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    INCOMPLETE = "INCOMPLETE"
    UNVALIDATED = "UNVALIDATED"


class DatasetQualityReport(BaseModel):
    total_bars: int = 0
    missing_bars: int = 0
    duplicate_bars: int = 0
    invalid_ohlc_bars: int = 0
    zero_or_negative_bars: int = 0
    impossible_spread_bars: int = 0
    time_gaps_count: int = 0
    is_valid: bool = False
    issues: list[str] = Field(default_factory=list)
    data_source: str = "UNKNOWN"
    spread_data_source: str = "ESTIMATED"


class DatasetInfo(BaseModel):
    dataset_id: str
    symbol: str
    timeframe: str
    start_utc: str
    end_utc: str
    bar_count: int
    parquet_path: str | None = None
    source: str
    quality: DatasetQualityReport


class TransactionCostConfig(BaseModel):
    spread_points: float | None = Field(default=None, ge=0.0)
    commission_per_lot: float = Field(default=7.0, ge=0.0)
    slippage_scenario: SlippageScenario = SlippageScenario.NORMAL
    slippage_points_override: float | None = Field(default=None, ge=0.0)
    swap_long_points: float = 0.0
    swap_short_points: float = 0.0
    contract_size: float = Field(default=100_000.0, gt=0.0)
    pip_size: float = Field(default=0.0001, gt=0.0)
    point_size: float = Field(default=0.00001, gt=0.0)
    tick_value: float = Field(default=1.0, gt=0.0)
    quote_to_account_rate: float = Field(default=1.0, gt=0.0)
    cost_source: CostSource = CostSource.ESTIMATED


class CostBreakdown(BaseModel):
    total_spread_cost: float = 0.0
    total_commission_cost: float = 0.0
    total_slippage_cost: float = 0.0
    total_swap_cost: float = 0.0
    total_transaction_cost: float = 0.0
    avg_cost_per_trade: float = 0.0
    cost_source: CostSource = CostSource.ESTIMATED
    notes: list[str] = Field(default_factory=list)


class BacktestConfig(BaseModel):
    strategy_id: str
    strategy_ids: list[str] = Field(default_factory=list)
    symbol: str = "EURUSD"
    symbols: list[str] = Field(default_factory=list)
    timeframe: str = "H1"
    timeframes: list[str] = Field(default_factory=list)
    start_utc: str | None = None
    end_utc: str | None = None
    bar_count: int = Field(default=500, ge=50, le=20_000)
    initial_balance: float = Field(default=10_000.0, gt=0.0)
    risk_per_trade_pct: float = Field(default=1.0, gt=0.0, le=25.0)
    fixed_lot_size: float | None = Field(default=0.10, gt=0.0, le=100.0)
    direction_mode: DirectionMode = DirectionMode.LONG_SHORT
    stop_loss_pips: float = Field(default=30.0, ge=0.0)
    take_profit_pips: float = Field(default=60.0, ge=0.0)
    trailing_stop_pips: float = Field(default=0.0, ge=0.0)
    break_even_trigger_pips: float = Field(default=0.0, ge=0.0)
    partial_close_pct: float = Field(default=0.0, ge=0.0, le=0.9)
    max_concurrent_positions: int = Field(default=1, ge=1, le=20)
    transaction_costs: TransactionCostConfig = Field(default_factory=TransactionCostConfig)
    walk_forward_enabled: bool = True
    wf_folds: int = Field(default=4, ge=2, le=12)
    wf_train_ratio: float = Field(default=0.70, ge=0.50, le=0.85)
    wf_anchored: bool = False
    monte_carlo_enabled: bool = True
    mc_simulations: int = Field(default=300, ge=50, le=2000)
    mc_seed: int = 42
    parameter_overrides: dict[str, Any] = Field(default_factory=dict)


class TradeRecord(BaseModel):
    trade_id: str
    strategy_id: str
    symbol: str
    timeframe: str
    direction: str
    entry_time_utc: str
    exit_time_utc: str
    entry_price: float
    exit_price: float
    lot_size: float
    gross_pnl: float
    spread_cost: float
    commission_cost: float
    slippage_cost: float
    swap_cost: float
    net_pnl: float
    pnl_pct: float
    r_multiple: float
    exit_reason: str
    conservative_intrabar_flag: bool = False
    cost_source: CostSource = CostSource.ESTIMATED


class PerformanceMetrics(BaseModel):
    win_rate: float = 0.0
    profit_factor: float = 0.0
    net_profit: float = 0.0
    gross_profit: float = 0.0
    gross_loss: float = 0.0
    expectancy: float = 0.0
    max_drawdown: float = 0.0
    max_drawdown_pct: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0
    recovery_factor: float = 0.0
    average_win: float = 0.0
    average_loss: float = 0.0
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    average_risk_to_reward: float = 0.0
    total_return_pct: float = 0.0
    volatility_annualized_pct: float = 0.0
    var_95_pct: float = 0.0
    cvar_95_pct: float = 0.0
    max_consecutive_wins: int = 0
    max_consecutive_losses: int = 0
    metrics_engine: str = "vectorbt+quantstats+empyrical"


class EquityPoint(BaseModel):
    timestamp_utc: str
    balance: float
    equity: float
    drawdown_pct: float


class MonthlyReturn(BaseModel):
    year: int
    month: int
    return_pct: float


class WalkForwardFold(BaseModel):
    fold_index: int
    train_start_utc: str
    train_end_utc: str
    test_start_utc: str
    test_end_utc: str
    train_bars: int
    test_bars: int
    in_sample_metrics: PerformanceMetrics
    out_of_sample_metrics: PerformanceMetrics
    degradation_ratio: float = 0.0


class WalkForwardResult(BaseModel):
    method: str
    folds: list[WalkForwardFold] = Field(default_factory=list)
    aggregate_is_metrics: PerformanceMetrics = Field(default_factory=PerformanceMetrics)
    aggregate_oos_metrics: PerformanceMetrics = Field(default_factory=PerformanceMetrics)
    oos_score: float = 0.0
    oos_consistency_pct: float = 0.0
    overfitting_detected: bool = False
    overfitting_reasons: list[str] = Field(default_factory=list)


class MonteCarloResult(BaseModel):
    simulations: int
    seed: int
    median_net_profit: float
    p5_net_profit: float
    p95_net_profit: float
    median_max_dd_pct: float
    p95_max_dd_pct: float
    p99_max_dd_pct: float
    probability_of_ruin_pct: float
    probability_of_profit_pct: float
    equity_percentile_bands: dict[str, list[float]] = Field(default_factory=dict)
    cost_stress_net_profit: float = 0.0


class StrategyValidationSummary(BaseModel):
    strategy_id: str
    symbol: str
    timeframe: str
    validation_status: ValidationVerdict
    oos_score: float = 0.0
    oos_win_rate: float = 0.0
    oos_profit_factor: float = 0.0
    oos_sharpe: float = 0.0
    oos_max_dd_pct: float = 0.0
    oos_trades: int = 0
    monte_carlo_p95_dd_pct: float = 0.0
    eligibility_note: str = "RESEARCH_ONLY_NOT_LIVE_APPROVED"
    reasons: list[str] = Field(default_factory=list)
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class BacktestRunResult(BaseModel):
    run_id: str
    strategy_id: str
    symbol: str
    timeframe: str
    mode: str = "BACKTEST"
    status: BacktestStatus
    status_reason: str | None = None
    config: BacktestConfig
    dataset_info: DatasetInfo | None = None
    metrics: PerformanceMetrics = Field(default_factory=PerformanceMetrics)
    in_sample_metrics: PerformanceMetrics | None = None
    out_of_sample_metrics: PerformanceMetrics | None = None
    cost_breakdown: CostBreakdown = Field(default_factory=CostBreakdown)
    trades: list[TradeRecord] = Field(default_factory=list)
    equity_curve: list[EquityPoint] = Field(default_factory=list)
    monthly_returns: list[MonthlyReturn] = Field(default_factory=list)
    walk_forward: WalkForwardResult | None = None
    monte_carlo: MonteCarloResult | None = None
    validation_summary: StrategyValidationSummary | None = None
    vectorbt_stats: dict[str, Any] = Field(default_factory=dict)
    duration_ms: float = 0.0
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class BatchBacktestRequest(BaseModel):
    config: BacktestConfig


class BatchBacktestResponse(BaseModel):
    batch_id: str
    total_runs: int
    completed_runs: int
    incomplete_runs: int
    failed_runs: int
    runs: list[BacktestRunResult] = Field(default_factory=list)


class MT5TesterStatus(BaseModel):
    terminal_installed: bool
    terminal_path: str | None = None
    bridge_mode: str
    automated_execution_supported: bool = False
    manual_steps: list[str] = Field(default_factory=list)
    generated_ini_preview: str = ""
    notes: list[str] = Field(default_factory=list)
