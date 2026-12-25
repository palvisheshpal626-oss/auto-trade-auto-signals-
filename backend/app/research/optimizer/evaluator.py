"""M16 Objective Evaluator, Chronological Split Guard, Overfitting & Stability Analyzer."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from app.research.backtester import VectorizedBacktestRunner
from app.research.models import (
    BacktestConfig,
    BacktestRunResult,
    MonteCarloResult,
    PerformanceMetrics,
    TransactionCostConfig,
)
from app.research.optimizer.models import (
    OptimizationObjective,
    OverfittingRiskReport,
    ParameterStabilityReport,
    ParamType,
    SearchSpaceSchema,
    StabilityPoint,
)
from app.research.optimizer.search_space import SearchSpaceManager
from app.strategies.base import BaseStrategy


def _finite(v: float, fallback: float = 0.0) -> float:
    return fallback if (math.isnan(v) or math.isinf(v)) else float(v)


def split_chronological_windows(
    candles: list[dict[str, Any]],
    train_ratio: float = 0.55,
    val_ratio: float = 0.20,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Strict chronological Train / Validation / OOS split without shuffling or lookahead."""
    n = len(candles)
    train_end = max(50, int(n * train_ratio))
    val_end = max(train_end + 30, int(n * (train_ratio + val_ratio)))
    val_end = min(val_end, max(train_end + 15, n - 30))
    train_slice = candles[:train_end]
    val_slice = candles[train_end:val_end]
    oos_slice = candles[val_end:]
    if train_slice and val_slice:
        assert str(train_slice[-1]["timestamp_utc"]) <= str(val_slice[0]["timestamp_utc"])
    if val_slice and oos_slice:
        assert str(val_slice[-1]["timestamp_utc"]) <= str(oos_slice[0]["timestamp_utc"])
    return train_slice, val_slice, oos_slice


class ObjectiveEvaluator:
    """Computes Optuna objective scores and directions from M15 metrics."""

    MINIMIZE_OBJECTIVES = {
        OptimizationObjective.MIN_MAX_DRAWDOWN,
        OptimizationObjective.MIN_TRANSACTION_COST,
    }

    @classmethod
    def directions(cls, objectives: list[OptimizationObjective]) -> list[str]:
        return ["minimize" if obj in cls.MINIMIZE_OBJECTIVES else "maximize" for obj in objectives]

    @staticmethod
    def extract_values(
        objectives: list[OptimizationObjective],
        val_metrics: PerformanceMetrics,
        oos_stability_score: float = 50.0,
        total_tx_cost: float = 0.0,
    ) -> list[float]:
        values: list[float] = []
        for obj in objectives:
            if obj == OptimizationObjective.SHARPE_RATIO:
                values.append(_finite(val_metrics.sharpe_ratio, -10.0))
            elif obj == OptimizationObjective.SORTINO_RATIO:
                values.append(_finite(val_metrics.sortino_ratio, -10.0))
            elif obj == OptimizationObjective.PROFIT_FACTOR:
                values.append(_finite(val_metrics.profit_factor, 0.0))
            elif obj == OptimizationObjective.EXPECTANCY:
                values.append(_finite(val_metrics.expectancy, -1000.0))
            elif obj == OptimizationObjective.NET_RETURN_PCT:
                values.append(_finite(val_metrics.total_return_pct, -100.0))
            elif obj == OptimizationObjective.RECOVERY_FACTOR:
                values.append(_finite(val_metrics.recovery_factor, -10.0))
            elif obj == OptimizationObjective.MIN_MAX_DRAWDOWN:
                values.append(_finite(val_metrics.max_drawdown_pct, 100.0))
            elif obj == OptimizationObjective.MIN_TRANSACTION_COST:
                values.append(_finite(total_tx_cost, 1e6))
            elif obj == OptimizationObjective.OOS_STABILITY:
                values.append(_finite(oos_stability_score, 0.0))
            else:
                values.append(0.0)
        return values


class OverfittingDetector:
    """Transparent heuristic overfitting & robustness risk evaluator."""

    def evaluate(
        self,
        train_metrics: PerformanceMetrics,
        oos_metrics: PerformanceMetrics,
        oos_run: BacktestRunResult | None,
        mc: MonteCarloResult | None,
        stability: ParameterStabilityReport | None,
        min_trades_required: int = 5,
    ) -> OverfittingRiskReport:
        flags: list[str] = []
        components: dict[str, float] = {}

        # 1. IS vs OOS gap (0..35)
        gap_risk = 0.0
        if train_metrics.net_profit > 0 and oos_metrics.net_profit <= 0:
            gap_risk += 25.0
            flags.append("Profitable in-sample but non-positive out-of-sample net profit.")
        if train_metrics.profit_factor > 1.4 and oos_metrics.profit_factor < 1.0:
            gap_risk += 10.0
            flags.append("Severe Profit Factor decay from training to OOS.")
        components["is_oos_gap"] = round(min(35.0, gap_risk), 2)

        # 2. Sample size adequacy (0..25)
        sample_risk = 0.0
        if oos_metrics.total_trades < min_trades_required:
            sample_risk = 25.0
            flags.append(
                f"Insufficient OOS trade sample "
                f"({oos_metrics.total_trades} < {min_trades_required})."
            )
        components["sample_size"] = sample_risk

        # 3. Single-trade concentration (0..15)
        conc_risk = 0.0
        if oos_run and oos_run.trades and oos_metrics.net_profit > 0:
            max_tr = max(t.net_pnl for t in oos_run.trades)
            if max_tr / max(oos_metrics.net_profit, 1e-6) > 0.55:
                conc_risk = 15.0
                flags.append("Over 55% of OOS net profit comes from a single trade.")
        components["single_trade_concentration"] = conc_risk

        # 4. Transaction cost sensitivity (0..15)
        cost_risk = 0.0
        if mc and oos_metrics.net_profit > 0 and mc.cost_stress_net_profit < 0:
            cost_risk = 15.0
            flags.append("Net profit turns negative under +50% transaction cost stress.")
        components["cost_sensitivity"] = cost_risk

        # 5. Parameter neighbourhood instability (0..10)
        stab_risk = 10.0 if (stability and stability.is_unstable) else 0.0
        if stability and stability.is_unstable:
            flags.append("Optimal parameters lie on a narrow/unstable performance peak.")
        components["parameter_instability"] = stab_risk

        total = round(min(100.0, sum(components.values())), 2)
        return OverfittingRiskReport(
            risk_score=total,
            is_high_risk=total >= 45.0,
            flags=flags,
            components=components,
        )


class ParameterStabilityAnalyzer:
    """Evaluates parameter-neighbourhood stability around a selected trial."""

    def __init__(self, runner: VectorizedBacktestRunner) -> None:
        self.runner = runner

    def analyze(
        self,
        trial_id: str,
        base_params: dict[str, Any],
        schema: SearchSpaceSchema,
        strategy: BaseStrategy,
        val_candles: list[dict[str, Any]],
        base_config: BacktestConfig,
        cost_cfg: TransactionCostConfig,
    ) -> ParameterStabilityReport:
        points: list[StabilityPoint] = []
        orig_strategy_params = dict(strategy.get_metadata().parameters)

        try:
            for spec in schema.parameters:
                if spec.param_type not in (ParamType.INT, ParamType.FLOAT, ParamType.LOG_FLOAT):
                    continue
                val = base_params.get(spec.name)
                if val is None or float(val) == 0.0:
                    continue

                for pct_label, mult in [("-15%", 0.85), ("+15%", 1.15)]:
                    cand_params = dict(base_params)
                    new_v = float(val) * mult
                    if spec.low is not None:
                        new_v = max(float(spec.low), new_v)
                    if spec.high is not None:
                        new_v = min(float(spec.high), new_v)
                    cand_params[spec.name] = (
                        int(round(new_v)) if spec.param_type == ParamType.INT else round(new_v, 4)
                    )

                    valid, _ = SearchSpaceManager().validate_params(
                        cand_params, schema, bar_count=len(val_candles)
                    )
                    if not valid:
                        continue

                    strat_ov, bt_ov = SearchSpaceManager.split_params(cand_params, schema)
                    strategy.get_metadata().parameters = {**orig_strategy_params, **strat_ov}
                    cfg = base_config.model_copy(update=bt_ov)
                    sim = self.runner.run_slice(
                        strategy=strategy,
                        candles=val_candles,
                        config=cfg,
                        cost_cfg=cost_cfg,
                        warmup_bars=min(25, max(5, len(val_candles) // 5)),
                    )
                    m: PerformanceMetrics = sim["metrics"]
                    points.append(
                        StabilityPoint(
                            parameter_name=spec.name,
                            parameter_value=cand_params[spec.name],
                            delta_label=pct_label,
                            oos_sharpe=m.sharpe_ratio,
                            oos_profit_factor=m.profit_factor,
                            oos_net_profit=m.net_profit,
                            oos_max_dd_pct=m.max_drawdown_pct,
                        )
                    )
        finally:
            strategy.get_metadata().parameters = orig_strategy_params

        if not points:
            return ParameterStabilityReport(
                base_trial_id=trial_id,
                stability_score=50.0,
                is_unstable=False,
                warnings=["No numeric neighbour perturbations produced valid configurations."],
                neighbourhood=[],
            )

        sharpes = np.array([p.oos_sharpe for p in points], dtype=np.float64)
        pfs = np.array([p.oos_profit_factor for p in points], dtype=np.float64)
        positive_pf_ratio = float(np.mean(pfs >= 1.0))
        sharpe_std = float(np.std(sharpes))
        score = max(0.0, min(100.0, (positive_pf_ratio * 70.0) + max(0.0, 30.0 - sharpe_std * 5.0)))
        warnings: list[str] = []
        is_unstable = score < 50.0
        if is_unstable:
            warnings.append(
                f"Low neighbourhood stability ({score:.1f}/100): nearby parameters degrade sharply."
            )

        return ParameterStabilityReport(
            base_trial_id=trial_id,
            stability_score=round(score, 2),
            is_unstable=is_unstable,
            warnings=warnings,
            neighbourhood=points[:24],
        )
