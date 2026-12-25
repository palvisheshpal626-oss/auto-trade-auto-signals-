"""Shared BaseStrategy helper & technical primitives for M12 Strategy Library."""

from collections.abc import Callable
from typing import Any

import numpy as np

from app.strategies.base import BaseStrategy, StrategyContext
from app.strategies.models import SignalDirection, StrategyCategory, StrategyMetadata

SignalRuleFn = Callable[
    [StrategyContext, dict[str, Any], dict[str, Any]],
    tuple[SignalDirection, float, list[str], list[str]],
]


class QuantRuleStrategy(BaseStrategy):
    """Concrete BaseStrategy executing a distinct documented quantitative rule."""

    def __init__(self, metadata: StrategyMetadata, rule_fn: SignalRuleFn) -> None:
        super().__init__(metadata)
        self._rule_fn = rule_fn

    def detect_entry(
        self, ctx: StrategyContext, feats: dict[str, Any]
    ) -> tuple[SignalDirection, float, list[str], list[str]]:
        return self._rule_fn(ctx, feats, self.metadata.parameters)


def ema(arr: np.ndarray, period: int) -> np.ndarray:
    if len(arr) == 0:
        return arr
    alpha = 2.0 / (period + 1.0)
    out = np.empty_like(arr, dtype=float)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def sma(arr: np.ndarray, period: int) -> float:
    if len(arr) < period:
        return float(np.mean(arr)) if len(arr) else 0.0
    return float(np.mean(arr[-period:]))


def rsi(arr: np.ndarray, period: int = 14) -> float:
    if len(arr) < period + 1:
        return 50.0
    diffs = np.diff(arr[-(period + 1) :])
    gains = np.where(diffs > 0, diffs, 0.0)
    losses = np.where(diffs < 0, -diffs, 0.0)
    ag, al = float(np.mean(gains)), float(np.mean(losses))
    if al < 1e-12:
        return 100.0 if ag > 0 else 50.0
    return 100.0 - (100.0 / (1.0 + ag / al))


def macd_vals(arr: np.ndarray) -> tuple[float, float, float]:
    if len(arr) < 35:
        return 0.0, 0.0, 0.0
    e12 = ema(arr, 12)
    e26 = ema(arr, 26)
    line = e12 - e26
    sig = ema(line, 9)
    return float(line[-1]), float(sig[-1]), float(line[-1] - sig[-1])


def bollinger(
    arr: np.ndarray, period: int = 20, num_std: float = 2.0
) -> tuple[float, float, float]:
    if len(arr) < period:
        m = float(np.mean(arr)) if len(arr) else 0.0
        return m, m, m
    win = arr[-period:]
    m = float(np.mean(win))
    sd = float(np.std(win, ddof=1))
    return m + num_std * sd, m, m - num_std * sd


def make_meta(
    sid: str,
    name: str,
    cat: StrategyCategory,
    desc: str,
    hyp: str,
    entry: str,
    exit_c: str,
    regimes: list[str],
    req_features: list[str] | None = None,
    req_sources: list[str] | None = None,
    params: dict[str, Any] | None = None,
    timeframes: list[str] | None = None,
) -> StrategyMetadata:
    p = dict(params or {"sl_atr_mult": 1.5, "tp_atr_mult": 2.5})
    return StrategyMetadata(
        strategy_id=sid,
        strategy_name=name,
        category=cat,
        description=desc,
        hypothesis=hyp,
        entry_conditions=entry,
        exit_conditions=exit_c,
        stop_loss_logic="ATR_MULTIPLIER",
        take_profit_logic="ATR_RR_TARGET",
        supported_market_regimes=regimes,
        required_features=req_features or [],
        required_data_sources=req_sources or ["M01_OHLCV", "M03_TA"],
        default_parameters=dict(p),
        parameters=p,
        supported_timeframes=timeframes or ["M5", "M15", "H1", "H4", "D1"],
    )
