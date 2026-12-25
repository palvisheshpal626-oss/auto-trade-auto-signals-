"""M16 Parameter Search-Space Builder & Constraint Validator."""

from __future__ import annotations

from typing import Any

import optuna

from app.research.optimizer.models import (
    ParameterSpec,
    ParamType,
    SearchSpaceSchema,
)
from app.strategies.base import BaseStrategy


class SearchSpaceManager:
    """Builds and validates parameter search spaces for M12 strategies without mutating defaults."""

    def build_schema(
        self,
        strategy: BaseStrategy,
        custom_specs: list[ParameterSpec] | None = None,
    ) -> SearchSpaceSchema:
        meta = strategy.get_metadata()
        if custom_specs:
            specs = [s.model_copy(deep=True) for s in custom_specs]
        else:
            specs = self._default_specs_for_strategy(dict(meta.default_parameters))

        constraints = [
            "tp_atr_mult must exceed sl_atr_mult when both are present.",
            "take_profit_pips must be >= stop_loss_pips * 1.1 when both > 0.",
            "break_even_trigger_pips must be < take_profit_pips when both > 0.",
            "Any fast/slow period pair (e.g., fast_ema < slow_ema) must satisfy fast < slow.",
            "Lookback periods must fit within 60% of available historical bar count.",
        ]
        return SearchSpaceSchema(
            strategy_id=meta.strategy_id,
            strategy_version=meta.strategy_version,
            category=meta.category.value,
            parameters=specs,
            constraints=constraints,
        )

    def _default_specs_for_strategy(self, default_params: dict[str, Any]) -> list[ParameterSpec]:
        specs: list[ParameterSpec] = []
        if "sl_atr_mult" in default_params:
            specs.append(
                ParameterSpec(
                    name="sl_atr_mult",
                    param_type=ParamType.FLOAT,
                    low=0.8,
                    high=3.0,
                    step=0.2,
                    target="STRATEGY_PARAM",
                    default_value=float(default_params["sl_atr_mult"]),
                    description="ATR Stop-Loss multiplier (strategy signal reference)",
                )
            )
        if "tp_atr_mult" in default_params:
            specs.append(
                ParameterSpec(
                    name="tp_atr_mult",
                    param_type=ParamType.FLOAT,
                    low=1.5,
                    high=5.0,
                    step=0.25,
                    target="STRATEGY_PARAM",
                    default_value=float(default_params["tp_atr_mult"]),
                    description="ATR Take-Profit multiplier (strategy signal reference)",
                )
            )

        # Include additional strategy-specific numeric/bool defaults
        for k, v in default_params.items():
            if k in ("sl_atr_mult", "tp_atr_mult"):
                continue
            if isinstance(v, bool):
                specs.append(
                    ParameterSpec(
                        name=k,
                        param_type=ParamType.BOOL,
                        choices=[True, False],
                        target="STRATEGY_PARAM",
                        default_value=v,
                    )
                )
            elif isinstance(v, int):
                lo = max(2, int(v * 0.5))
                hi = max(lo + 2, int(v * 2.0))
                specs.append(
                    ParameterSpec(
                        name=k,
                        param_type=ParamType.INT,
                        low=float(lo),
                        high=float(hi),
                        step=1.0,
                        target="STRATEGY_PARAM",
                        default_value=v,
                    )
                )
            elif isinstance(v, float):
                lo = max(0.05, round(v * 0.5, 4))
                hi = max(lo + 0.1, round(v * 2.0, 4))
                specs.append(
                    ParameterSpec(
                        name=k,
                        param_type=ParamType.FLOAT,
                        low=lo,
                        high=hi,
                        target="STRATEGY_PARAM",
                        default_value=v,
                    )
                )

        # M15 execution risk parameters consumed directly by VectorizedBacktestRunner
        specs.extend(
            [
                ParameterSpec(
                    name="stop_loss_pips",
                    param_type=ParamType.INT,
                    low=15.0,
                    high=60.0,
                    step=5.0,
                    target="BACKTEST_CONFIG",
                    default_value=30,
                    description="Execution Stop-Loss distance in pips",
                ),
                ParameterSpec(
                    name="take_profit_pips",
                    param_type=ParamType.INT,
                    low=30.0,
                    high=120.0,
                    step=10.0,
                    target="BACKTEST_CONFIG",
                    default_value=60,
                    description="Execution Take-Profit distance in pips",
                ),
                ParameterSpec(
                    name="trailing_stop_pips",
                    param_type=ParamType.INT,
                    low=0.0,
                    high=45.0,
                    step=15.0,
                    target="BACKTEST_CONFIG",
                    default_value=0,
                    description="Trailing stop distance in pips (0 = disabled)",
                ),
                ParameterSpec(
                    name="break_even_trigger_pips",
                    param_type=ParamType.INT,
                    low=0.0,
                    high=30.0,
                    step=10.0,
                    target="BACKTEST_CONFIG",
                    default_value=0,
                    description="Break-even trigger in pips (0 = disabled)",
                ),
            ]
        )
        return specs

    def suggest_from_trial(
        self,
        trial: optuna.Trial,
        schema: SearchSpaceSchema,
    ) -> dict[str, Any]:
        """Suggest a trial parameter dictionary using Optuna's typed suggest API."""
        proposed: dict[str, Any] = {}
        for spec in schema.parameters:
            if spec.param_type == ParamType.INT:
                lo = int(spec.low if spec.low is not None else 1)
                hi = int(spec.high if spec.high is not None else 100)
                step = int(spec.step) if spec.step else 1
                proposed[spec.name] = trial.suggest_int(spec.name, lo, hi, step=step)
            elif spec.param_type in (ParamType.FLOAT, ParamType.LOG_FLOAT):
                lo = float(spec.low if spec.low is not None else 0.1)
                hi = float(spec.high if spec.high is not None else 10.0)
                is_log = spec.log or spec.param_type == ParamType.LOG_FLOAT
                step = None if is_log else spec.step
                proposed[spec.name] = round(
                    float(trial.suggest_float(spec.name, lo, hi, step=step, log=is_log)),
                    4,
                )
            elif spec.param_type == ParamType.CATEGORICAL:
                choices = spec.choices or [spec.default_value]
                proposed[spec.name] = trial.suggest_categorical(spec.name, choices)
            elif spec.param_type == ParamType.BOOL:
                proposed[spec.name] = trial.suggest_categorical(spec.name, [True, False])
        return proposed

    def validate_params(
        self,
        params: dict[str, Any],
        schema: SearchSpaceSchema,
        bar_count: int = 500,
    ) -> tuple[bool, list[str]]:
        """Validate parameter ranges and cross-parameter dependencies before M15 execution."""
        reasons: list[str] = []
        spec_map = {s.name: s for s in schema.parameters}

        for name, val in params.items():
            spec = spec_map.get(name)
            if spec is None:
                reasons.append(f"Unsupported parameter '{name}' for strategy {schema.strategy_id}.")
                continue
            if spec.param_type in (ParamType.INT, ParamType.FLOAT, ParamType.LOG_FLOAT):
                try:
                    num = float(val)
                except (TypeError, ValueError):
                    reasons.append(f"Parameter '{name}' must be numeric.")
                    continue
                if spec.low is not None and num < spec.low - 1e-9:
                    reasons.append(f"Parameter '{name}' ({num}) < minimum {spec.low}.")
                if spec.high is not None and num > spec.high + 1e-9:
                    reasons.append(f"Parameter '{name}' ({num}) > maximum {spec.high}.")

            if "period" in name.lower() or "lookback" in name.lower():
                try:
                    if float(val) > bar_count * 0.6:
                        reasons.append(
                            f"Lookback '{name}' ({val}) exceeds 60% of dataset ({bar_count} bars)."
                        )
                except (TypeError, ValueError):
                    pass

        if "sl_atr_mult" in params and "tp_atr_mult" in params:
            if float(params["tp_atr_mult"]) <= float(params["sl_atr_mult"]):
                reasons.append("tp_atr_mult must be strictly greater than sl_atr_mult.")

        sl_p = float(params.get("stop_loss_pips", 0) or 0)
        tp_p = float(params.get("take_profit_pips", 0) or 0)
        be_p = float(params.get("break_even_trigger_pips", 0) or 0)
        if sl_p > 0 and tp_p > 0 and tp_p < sl_p * 1.1:
            reasons.append("take_profit_pips must be at least 1.1x stop_loss_pips.")
        if be_p > 0 and tp_p > 0 and be_p >= tp_p:
            reasons.append("break_even_trigger_pips must be strictly below take_profit_pips.")

        # Generic fast < slow period dependency checks
        for fast_k, slow_k in [
            ("fast_ema", "slow_ema"),
            ("ema_fast", "ema_slow"),
            ("macd_fast", "macd_slow"),
            ("fast_period", "slow_period"),
        ]:
            if fast_k in params and slow_k in params:
                if float(params[fast_k]) >= float(params[slow_k]):
                    reasons.append(f"{fast_k} must be strictly less than {slow_k}.")

        return len(reasons) == 0, reasons

    @staticmethod
    def split_params(
        params: dict[str, Any],
        schema: SearchSpaceSchema,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Separate strategy parameter overrides from M15 BacktestConfig execution overrides."""
        strat_overrides: dict[str, Any] = {}
        bt_overrides: dict[str, Any] = {}
        spec_map = {s.name: s for s in schema.parameters}
        for k, v in params.items():
            spec = spec_map.get(k)
            if spec and spec.target == "BACKTEST_CONFIG":
                bt_overrides[k] = v
            else:
                strat_overrides[k] = v
        return strat_overrides, bt_overrides
