"""Pydantic v2 contracts for M16 Optuna Strategy Parameter Optimizer."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from app.research.models import (
    MonteCarloResult,
    PerformanceMetrics,
    SlippageScenario,
    WalkForwardFold,
)


class OptunaSamplerType(StrEnum):
    TPE = "TPE"
    RANDOM = "RANDOM"
    GRID = "GRID"
    CMA_ES = "CMA_ES"
    NSGA_II = "NSGA_II"


class OptimizationObjective(StrEnum):
    SHARPE_RATIO = "SHARPE_RATIO"
    SORTINO_RATIO = "SORTINO_RATIO"
    PROFIT_FACTOR = "PROFIT_FACTOR"
    EXPECTANCY = "EXPECTANCY"
    NET_RETURN_PCT = "NET_RETURN_PCT"
    RECOVERY_FACTOR = "RECOVERY_FACTOR"
    MIN_MAX_DRAWDOWN = "MIN_MAX_DRAWDOWN"
    MIN_TRANSACTION_COST = "MIN_TRANSACTION_COST"
    OOS_STABILITY = "OOS_STABILITY"


class StudyStatus(StrEnum):
    CREATED = "CREATED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    PAUSED = "PAUSED"


class CandidateStatus(StrEnum):
    CANDIDATE = "CANDIDATE"
    VALIDATED_AWAITING_PAPER = "VALIDATED_AWAITING_PAPER"
    REJECTED = "REJECTED"
    OPTIMIZATION_UNSTABLE = "OPTIMIZATION_UNSTABLE"


class ParamType(StrEnum):
    INT = "INT"
    FLOAT = "FLOAT"
    LOG_FLOAT = "LOG_FLOAT"
    CATEGORICAL = "CATEGORICAL"
    BOOL = "BOOL"


class ParameterSpec(BaseModel):
    name: str
    param_type: ParamType
    low: float | None = None
    high: float | None = None
    step: float | None = None
    choices: list[Any] = Field(default_factory=list)
    log: bool = False
    target: str = "STRATEGY_PARAM"  # STRATEGY_PARAM | BACKTEST_CONFIG
    default_value: Any = None
    description: str = ""


class SearchSpaceSchema(BaseModel):
    strategy_id: str
    strategy_version: str
    category: str
    parameters: list[ParameterSpec] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)


class OptimizerStudyConfig(BaseModel):
    study_name: str = ""
    strategy_id: str
    asset_class: str = "FOREX"
    symbol: str = "EURUSD"
    symbols: list[str] = Field(default_factory=list)
    timeframe: str = "H1"
    timeframes: list[str] = Field(default_factory=list)
    combined_objective_mode: str = "INDEPENDENT"  # INDEPENDENT | PORTFOLIO_MEAN
    sampler: OptunaSamplerType = OptunaSamplerType.TPE
    sampler_reason: str = (
        "TPE (Tree-structured Parzen Estimator) selected as primary Bayesian sampler "
        "for mixed continuous/discrete parameter spaces."
    )
    objectives: list[OptimizationObjective] = Field(
        default_factory=lambda: [
            OptimizationObjective.SHARPE_RATIO,
            OptimizationObjective.MIN_MAX_DRAWDOWN,
        ]
    )
    n_trials: int = Field(default=12, ge=3, le=500)
    n_jobs: int = Field(default=1, ge=1, le=4)
    timeout_seconds: int = Field(default=300, ge=10, le=3600)
    bar_count: int = Field(default=320, ge=120, le=20_000)
    initial_balance: float = Field(default=10_000.0, gt=0.0)
    walk_forward_enabled: bool = True
    wf_folds: int = Field(default=3, ge=2, le=10)
    wf_anchored: bool = False
    monte_carlo_enabled: bool = True
    mc_simulations: int = Field(default=200, ge=50, le=2000)
    mc_seed: int = 42
    slippage_scenario: SlippageScenario = SlippageScenario.NORMAL
    commission_per_lot: float = Field(default=7.0, ge=0.0)
    min_trades_required: int = Field(default=5, ge=1, le=200)
    seed: int = 42
    custom_search_space: list[ParameterSpec] = Field(default_factory=list)


class TrialRecord(BaseModel):
    trial_id: str
    trial_number: int
    status: str  # COMPLETE | PRUNED | FAIL
    parameters: dict[str, Any] = Field(default_factory=dict)
    objective_values: list[float] = Field(default_factory=list)
    backtest_id: str | None = None
    train_metrics: PerformanceMetrics | None = None
    val_metrics: PerformanceMetrics | None = None
    oos_metrics: PerformanceMetrics | None = None
    duration_ms: float = 0.0
    failure_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)


class StabilityPoint(BaseModel):
    parameter_name: str
    parameter_value: Any
    delta_label: str
    oos_sharpe: float = 0.0
    oos_profit_factor: float = 0.0
    oos_net_profit: float = 0.0
    oos_max_dd_pct: float = 0.0


class ParameterStabilityReport(BaseModel):
    base_trial_id: str
    stability_score: float = 0.0
    is_unstable: bool = False
    warnings: list[str] = Field(default_factory=list)
    neighbourhood: list[StabilityPoint] = Field(default_factory=list)


class OverfittingRiskReport(BaseModel):
    risk_score: float = 0.0
    is_high_risk: bool = False
    disclaimer: str = (
        "Heuristic overfitting indicator (0-100) from IS/OOS gap, trade sample size, "
        "cost sensitivity, and parameter stability; not a universal probability."
    )
    flags: list[str] = Field(default_factory=list)
    components: dict[str, float] = Field(default_factory=dict)


class StrategyVersionCandidate(BaseModel):
    candidate_id: str
    study_id: str
    trial_id: str
    strategy_id: str
    original_version: str
    optimized_version: str
    original_parameters: dict[str, Any] = Field(default_factory=dict)
    optimized_parameters: dict[str, Any] = Field(default_factory=dict)
    parameter_diff: dict[str, dict[str, Any]] = Field(default_factory=dict)
    oos_metrics: PerformanceMetrics | None = None
    monte_carlo: MonteCarloResult | None = None
    overfitting_report: OverfittingRiskReport | None = None
    stability_report: ParameterStabilityReport | None = None
    status: CandidateStatus = CandidateStatus.CANDIDATE
    live_eligible: bool = False
    notes: list[str] = Field(default_factory=list)
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class OptimizerStudyResult(BaseModel):
    study_id: str
    study_name: str
    config: OptimizerStudyConfig
    status: StudyStatus = StudyStatus.CREATED
    status_reason: str | None = None
    sampler_used: OptunaSamplerType = OptunaSamplerType.TPE
    sampler_reason: str = ""
    dataset_id: str | None = None
    dataset_range: str | None = None
    completed_trials: int = 0
    pruned_trials: int = 0
    failed_trials: int = 0
    best_trial_id: str | None = None
    pareto_trial_ids: list[str] = Field(default_factory=list)
    trials: list[TrialRecord] = Field(default_factory=list)
    walk_forward_folds: list[WalkForwardFold] = Field(default_factory=list)
    best_candidate: StrategyVersionCandidate | None = None
    elapsed_ms: float = 0.0
    created_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    completed_at_utc: str | None = None
