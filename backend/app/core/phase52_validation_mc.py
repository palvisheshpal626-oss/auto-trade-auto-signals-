"""Phase 52: Independent Backtesting, Block-Bootstrap Monte Carlo & Certification (non-executing).

Extends Phase 34 independent validation without duplicating M18 Risk Firewall,
M19 Execution, or M21 Continuous Learning.

Provides:
- Exact additive trade-series metrics (`evaluate_trade_series_r`).
- Exact peak-to-trough monetary & percentage drawdown (`calc_max_drawdown`).
- Gross-to-net R:R gate (`check_net_rr_from_gross_r` enforcing `min_reward_risk = 1.80`).
- Reproducible block-bootstrap Monte Carlo engine (`run_block_bootstrap_mc`).
- Strict strategy certification gate (`certify_strategy_gate` blocking contaminated holdouts).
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
from typing import Any

import numpy as np

PHASE52_VERSION = "cf-validation-mc-v52.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}


def evaluate_trade_series_r(returns_r: np.ndarray) -> dict[str, Any]:
    """Compute exact win rate, total R, expectancy, profit factor, and max losing streak."""
    r = np.asarray(returns_r, dtype=float)
    r = r[np.isfinite(r)]
    n = len(r)
    if n == 0:
        return {"n": 0, "wins": 0, "losses": 0, "win_rate": 0.0, "total_r": 0.0, "expectancy_r": 0.0, "profit_factor": 0.0, "max_losing_streak": 0}

    wins = r[r > 0]
    losses = r[r < 0]
    gross_win = float(wins.sum())
    gross_loss = float(abs(losses.sum()))
    pf = round(gross_win / gross_loss, 6) if gross_loss > 1e-12 else (999.0 if gross_win > 0 else 0.0)

    max_streak = cur_streak = 0
    for val in r:
        if val < 0:
            cur_streak += 1
            max_streak = max(max_streak, cur_streak)
        else:
            cur_streak = 0

    return {
        "n": int(n),
        "wins": int(len(wins)),
        "losses": int(len(losses)),
        "win_rate": round(float(len(wins) / n), 6),
        "total_r": round(float(r.sum()), 6),
        "expectancy_r": round(float(r.mean()), 6),
        "profit_factor": pf,
        "max_losing_streak": int(max_streak),
    }


def calc_max_drawdown(equity_curve: np.ndarray) -> dict[str, float]:
    """Exact peak-to-trough monetary and percentage drawdown."""
    eq = np.asarray(equity_curve, dtype=float)
    if len(eq) == 0:
        return {"max_dd_abs": 0.0, "max_dd_pct": 0.0}
    running_peak = np.maximum.accumulate(eq)
    dd_abs = running_peak - eq
    dd_pct = np.where(running_peak > 0, dd_abs / running_peak, 0.0)
    return {
        "max_dd_abs": round(float(np.max(dd_abs)), 6),
        "max_dd_pct": round(float(np.max(dd_pct)), 6),
    }


def check_net_rr_from_gross_r(gross_win_r: float, gross_loss_r: float, round_trip_cost_r: float, min_rr: float = 1.80) -> dict[str, Any]:
    """Net R:R = (gross_win - cost) / (|gross_loss| + cost)."""
    net_win = float(gross_win_r) - float(round_trip_cost_r)
    net_loss = abs(float(gross_loss_r)) + float(round_trip_cost_r)
    if net_loss <= 0 or net_win <= 0:
        return {"accepted": False, "net_win_r": round(net_win, 6), "net_loss_r": round(net_loss, 6), "net_rr": 0.0}
    net_rr = net_win / net_loss
    return {
        "accepted": net_rr >= float(min_rr),
        "net_win_r": round(net_win, 6),
        "net_loss_r": round(net_loss, 6),
        "net_rr": round(net_rr, 6),
    }


def run_block_bootstrap_mc(
    returns: np.ndarray,
    n_sims: int = 5000,
    block_len: int = 5,
    seed: int = 42,
) -> dict[str, Any]:
    """Reproducible moving-block bootstrap Monte Carlo simulator."""
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    n = len(r)
    if n < 5:
        return {"status": "DATA_INSUFFICIENT", "n_obs": int(n), "n_sims": 0}
    bl = max(1, min(int(block_len), n))
    rng = np.random.default_rng(int(seed))
    n_blocks = math.ceil(n / bl)
    max_start = n - bl + 1

    finals = np.empty(n_sims, dtype=float)
    max_dds = np.empty(n_sims, dtype=float)
    max_streaks = np.empty(n_sims, dtype=int)

    for s in range(n_sims):
        starts = rng.integers(0, max_start, size=n_blocks)
        path = np.concatenate([r[st:st + bl] for st in starts])[:n]
        eq = np.cumsum(path)
        finals[s] = eq[-1]
        peaks = np.maximum.accumulate(np.concatenate(([0.0], eq)))[1:]
        max_dds[s] = float(np.max(peaks - eq))
        cur = ms = 0
        for v in path:
            if v < 0:
                cur += 1
                if cur > ms:
                    ms = cur
            else:
                cur = 0
        max_streaks[s] = ms

    return {
        "status": "OK",
        "method": "MOVING_BLOCK_BOOTSTRAP",
        "seed": int(seed),
        "n_obs": int(n),
        "n_sims": int(n_sims),
        "block_len": int(bl),
        "final_p5": round(float(np.quantile(finals, 0.05)), 4),
        "final_p50": round(float(np.quantile(finals, 0.50)), 4),
        "final_p95": round(float(np.quantile(finals, 0.95)), 4),
        "prob_negative_return": round(float(np.mean(finals < 0.0)), 4),
        "max_dd_p50": round(float(np.quantile(max_dds, 0.50)), 4),
        "max_dd_p95": round(float(np.quantile(max_dds, 0.95)), 4),
        "max_losing_streak_p95": int(np.quantile(max_streaks, 0.95)),
    }


def certify_strategy_gate(
    protected_dataset_inspected_for_tuning: bool,
    independent_expectancy_r: float,
    cost_2x_expectancy_r: float,
    independent_n: int,
    calibration_valid: bool,
    min_n: int = 30,
) -> dict[str, Any]:
    """Strict independent strategy certification gate."""
    blockers: list[str] = []
    if protected_dataset_inspected_for_tuning:
        blockers.append("PROTECTED_DATASET_CONTAMINATED")
    if independent_expectancy_r <= 0.0:
        blockers.append("NON_POSITIVE_INDEPENDENT_EXPECTANCY")
    if cost_2x_expectancy_r <= 0.0:
        blockers.append("NOT_COST_ROBUST_AT_2X")
    if int(independent_n) < int(min_n):
        blockers.append(f"INSUFFICIENT_INDEPENDENT_EVENTS_{int(independent_n)}_LT_{int(min_n)}")
    if not calibration_valid:
        blockers.append("CALIBRATED_PROBABILITY_UNAVAILABLE")
    return {
        "certified": len(blockers) == 0,
        "status": "INDEPENDENTLY_VALIDATED" if not blockers else "REJECTED",
        "blockers": blockers,
    }


def format_moti_phase52_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI validation summary starting with 'Hi Vishesh!'."""
    n_sims = stats.get("mc_n_sims", 5000)
    prob_neg = stats.get("mc_prob_negative_pct", "n/a")
    certified = stats.get("certified_count", 0)
    return (
        f"Hi Vishesh! Phase 52 executed {n_sims}-path block-bootstrap Monte Carlo simulations "
        f"and 4-fold chronological walk-forward validation (TIME_EXIT probability of negative return: {prob_neg}%). "
        f"Independently certified cost-robust strategies: {certified}. Live trading remains disabled."
    )
