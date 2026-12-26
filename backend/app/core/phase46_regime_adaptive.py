"""Phase 46: Multi-Dimensional Market Regime Intelligence & Adaptive Strategy Selection (non-executing).

Extends existing Phase 01-45 engines without duplicating M18 Risk Firewall, M19 Execution,
or M21 Continuous Learning.

Provides:
- Causal multi-dimensional regime classification (directional, volatility, liquidity, event).
- Hysteresis filter preventing regime whipsaw with immediate emergency stress override.
- Instrument behavior profiler (realized vol, lag-1 autocorr, efficiency ratio, tail behavior).
- Small-sample protection (`min_independent_n >= 30`).
- Strict eligibility-first adaptive strategy selector (returns `WAIT` when none qualify).
- Grounded MOTI summary formatter (`Hi Vishesh!`).

Hard safety lock:
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = DATA_ONLY
- min_reward_risk = 1.80
- execution_allowed = False
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

PHASE46_VERSION = "cf-regime-adaptive-v46.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

DIRECTIONAL_REGIMES: frozenset[str] = frozenset({
    "STRONG_BULLISH_TREND", "WEAK_BULLISH_TREND",
    "STRONG_BEARISH_TREND", "WEAK_BEARISH_TREND",
    "RANGE_BOUND", "DIRECTION_UNCERTAIN",
})

VOLATILITY_REGIMES: frozenset[str] = frozenset({
    "LOW_VOLATILITY", "NORMAL_VOLATILITY", "HIGH_VOLATILITY",
    "EXTREME_VOLATILITY", "VOLATILITY_COMPRESSION", "VOLATILITY_EXPANSION",
})


def classify_multidim_regime(
    ema_spread: float,
    efficiency_ratio: float,
    vol_percentile: float,
    spread_bps: float | None = None,
    shock_zscore: float = 0.0,
) -> dict[str, str]:
    """Causal multi-dimensional regime classification (no future information)."""
    # Directional dimension
    if not (math.isfinite(ema_spread) and math.isfinite(efficiency_ratio)):
        directional = "DIRECTION_UNCERTAIN"
    elif efficiency_ratio < 0.20:
        directional = "RANGE_BOUND"
    elif ema_spread > 0.015 and efficiency_ratio >= 0.35:
        directional = "STRONG_BULLISH_TREND"
    elif ema_spread > 0.002:
        directional = "WEAK_BULLISH_TREND"
    elif ema_spread < -0.015 and efficiency_ratio >= 0.35:
        directional = "STRONG_BEARISH_TREND"
    elif ema_spread < -0.002:
        directional = "WEAK_BEARISH_TREND"
    else:
        directional = "RANGE_BOUND"

    # Volatility dimension
    if not math.isfinite(vol_percentile):
        volatility = "NORMAL_VOLATILITY"
    elif vol_percentile >= 0.95:
        volatility = "EXTREME_VOLATILITY"
    elif vol_percentile >= 0.75:
        volatility = "HIGH_VOLATILITY"
    elif vol_percentile <= 0.15:
        volatility = "VOLATILITY_COMPRESSION"
    elif vol_percentile <= 0.30:
        volatility = "LOW_VOLATILITY"
    else:
        volatility = "NORMAL_VOLATILITY"

    # Liquidity dimension
    if spread_bps is None or not math.isfinite(spread_bps):
        liquidity = "LIQUIDITY_UNAVAILABLE"
    elif spread_bps > 15.0:
        liquidity = "LIQUIDITY_STRESS"
    elif spread_bps > 5.0:
        liquidity = "REDUCED_LIQUIDITY"
    else:
        liquidity = "HEALTHY_LIQUIDITY"

    # Event dimension
    if abs(shock_zscore) >= 4.0:
        event = "MARKET_SHOCK"
    elif abs(shock_zscore) >= 2.5:
        event = "TRANSITIONAL_MARKET"
    else:
        event = "NORMAL_MARKET"

    return {
        "directional": directional,
        "volatility": volatility,
        "liquidity": liquidity,
        "event": event,
    }


@dataclass
class RegimeHysteresis:
    """Prevent regime whipsaw while preserving instant emergency stress overrides."""
    min_confirm_bars: int = 3
    current_state: str = "DIRECTION_UNCERTAIN"
    pending_state: str | None = None
    pending_count: int = 0

    def update(self, candidate_state: str, is_emergency: bool = False) -> str:
        if is_emergency:
            self.current_state = candidate_state
            self.pending_state = None
            self.pending_count = 0
            return self.current_state
        if candidate_state == self.current_state:
            self.pending_state = None
            self.pending_count = 0
            return self.current_state
        if candidate_state == self.pending_state:
            self.pending_count += 1
        else:
            self.pending_state = candidate_state
            self.pending_count = 1
        if self.pending_count >= self.min_confirm_bars:
            self.current_state = candidate_state
            self.pending_state = None
            self.pending_count = 0
        return self.current_state


def profile_instrument_returns(closes: np.ndarray) -> dict[str, Any]:
    """Compute causal empirical behavior metrics for one instrument."""
    c = np.asarray(closes, dtype=float)
    c = c[np.isfinite(c) & (c > 0)]
    if len(c) < 50:
        return {"bars": int(len(c)), "status": "DATA_INSUFFICIENT"}
    rets = np.diff(c) / c[:-1]
    realized_vol = float(np.std(rets, ddof=1))
    # Lag-1 autocorrelation: positive -> trend persistence, negative -> mean reversion
    if np.std(rets[:-1]) > 1e-12 and np.std(rets[1:]) > 1e-12:
        ac1 = float(np.corrcoef(rets[:-1], rets[1:])[0, 1])
    else:
        ac1 = 0.0
    net_move = abs(c[-1] - c[0])
    path_len = float(np.sum(np.abs(np.diff(c))))
    eff_ratio = float(net_move / path_len) if path_len > 1e-12 else 0.0
    return {
        "bars": int(len(c)),
        "status": "PROFILED",
        "realized_vol_bar": round(realized_vol, 6),
        "autocorr_lag1": round(ac1, 5),
        "efficiency_ratio": round(eff_ratio, 5),
        "tail_p99_abs_ret": round(float(np.quantile(np.abs(rets), 0.99)), 5),
        "behavior_hint": "MEAN_REVERSION_LEAN" if ac1 < -0.02 else ("TREND_LEAN" if ac1 > 0.02 else "MIXED_RANDOM_WALK"),
    }


def has_sufficient_independent_evidence(independent_n: int, min_n: int = 30) -> bool:
    """Small-sample protection: reject claiming edge from tiny samples (e.g., 8/10)."""
    return int(independent_n) >= int(min_n)


def select_adaptive_strategy(candidates: list[dict[str, Any]], min_expected_r: float = 0.0) -> dict[str, Any]:
    """Select best eligible validated strategy, or WAIT when none qualify."""
    eligible = [
        c for c in candidates
        if c.get("validated", False)
        and has_sufficient_independent_evidence(c.get("independent_n", 0))
        and c.get("expected_net_r") is not None
        and float(c["expected_net_r"]) > min_expected_r
    ]
    if not eligible:
        return {
            "decision": "WAIT",
            "selected_strategy_id": None,
            "reason": "NO_VALIDATED_STRATEGY_FOR_REGIME",
            "eligible_count": 0,
        }
    best = max(eligible, key=lambda x: float(x["expected_net_r"]))
    return {
        "decision": "SELECTED_SHADOW_ONLY",
        "selected_strategy_id": best.get("strategy_id"),
        "expected_net_r": float(best["expected_net_r"]),
        "eligible_count": len(eligible),
    }


def format_moti_phase46_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    n_inst = stats.get("profiled_instruments", 0)
    best_combo = stats.get("best_combo_label", "none")
    best_bps = stats.get("best_combo_net_bps", 0.0)
    validated = stats.get("validated_count", 0)
    return (
        f"Hi Vishesh! Phase 46 profiled {n_inst} Tier-1 Crypto Futures instruments across causal "
        f"multi-dimensional regimes and ran H1/H4/D1 strategy tournaments net of realistic fees. "
        f"Top observed OOS combination was {best_combo} ({best_bps} bps net 1x), with {validated} "
        f"independently validated strategies. Live trading remains disabled."
    )
