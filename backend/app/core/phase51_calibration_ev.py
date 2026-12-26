"""Phase 51: Advanced Probability Calibration & Expected Value Intelligence (non-executing).

Extends Phase 12 & Phase 48-50 research stack without duplicating M18 Risk Firewall,
M19 Execution, or M21 Continuous Learning.

Provides:
- Exact Brier Score, Brier Skill Score (handles zero reference Brier -> None), Log Loss.
- Expected Calibration Error (ECE) over equal-width bins.
- Mutual-exclusivity probability coherence validator (`P(WIN)+P(LOSS)+P(BE) = 1`).
- Strict calibrator compatibility guard (version & horizon match required).
- Binary EV, break-even probability, and candidate-level EV calculators.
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

PHASE51_VERSION = "cf-calibration-ev-v51.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}


def calc_brier_score(probs: np.ndarray, outcomes: np.ndarray) -> float:
    p = np.asarray(probs, dtype=float)
    y = np.asarray(outcomes, dtype=float)
    return round(float(np.mean((p - y) ** 2)), 6)


def calc_brier_skill_score(model_brier: float, reference_brier: float) -> float | None:
    rb = float(reference_brier)
    if rb <= 0.0 or not math.isfinite(rb):
        return None
    return round(1.0 - (float(model_brier) / rb), 6)


def calc_log_loss(probs: np.ndarray, outcomes: np.ndarray, eps: float = 1e-7) -> float:
    p = np.clip(np.asarray(probs, dtype=float), eps, 1.0 - eps)
    y = np.asarray(outcomes, dtype=float)
    return round(float(-np.mean(y * np.log(p) + (1.0 - y) * np.log(1.0 - p))), 6)


def calc_ece(probs: np.ndarray, outcomes: np.ndarray, n_bins: int = 10) -> float:
    p = np.asarray(probs, dtype=float)
    y = np.asarray(outcomes, dtype=float)
    n = len(p)
    if n == 0:
        return 0.0
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        mask = (p >= edges[i]) & (p < edges[i + 1] if i < n_bins - 1 else p <= edges[i + 1])
        cnt = int(mask.sum())
        if cnt > 0:
            ece += (cnt / n) * abs(float(np.mean(p[mask])) - float(np.mean(y[mask])))
    return round(ece, 6)


def validate_probability_coherence(p_win: float, p_loss: float, p_break_even: float = 0.0, tol: float = 1e-4) -> bool:
    vals = [float(p_win), float(p_loss), float(p_break_even)]
    if any((not math.isfinite(v) or v < 0.0 or v > 1.0) for v in vals):
        return False
    return abs(sum(vals) - 1.0) <= tol


def check_calibrator_compatibility(
    calibrator_meta: dict[str, Any] | None,
    model_version: str,
    prediction_horizon: str,
) -> tuple[bool, str]:
    if not calibrator_meta:
        return False, "CALIBRATION_UNAVAILABLE"
    if calibrator_meta.get("model_version") != model_version:
        return False, "INCOMPATIBLE_MODEL_VERSION"
    if calibrator_meta.get("prediction_horizon") != prediction_horizon:
        return False, "INCOMPATIBLE_PREDICTION_HORIZON"
    return True, "COMPATIBLE"


def calc_binary_ev_r(p_win: float, avg_win_r: float, p_loss: float, avg_abs_loss_r: float) -> float:
    return round(float(p_win) * float(avg_win_r) - float(p_loss) * abs(float(avg_abs_loss_r)), 6)


def calc_breakeven_prob(avg_win_r: float, avg_abs_loss_r: float) -> float:
    w = float(avg_win_r)
    l = abs(float(avg_abs_loss_r))
    if w <= 0 or l <= 0:
        raise ValueError("Payoffs must be positive")
    return round(l / (w + l), 6)


def qualify_ev_decision(
    expected_net_r: float,
    strategy_validated: bool,
    net_reward_risk: float,
    personal_capital_ok: bool,
    min_rr: float = 1.80,
) -> dict[str, Any]:
    reasons: list[str] = []
    if not strategy_validated:
        reasons.append("NO_VALIDATED_STRATEGY")
    if expected_net_r <= 0.0:
        reasons.append("NEGATIVE_EXPECTED_VALUE")
    if net_reward_risk < min_rr:
        reasons.append("INSUFFICIENT_REWARD_RISK")
    if not personal_capital_ok:
        reasons.append("PERSONAL_CAPITAL_INSUFFICIENT")
    return {
        "decision": "WAIT" if reasons else "QUALIFIED_SHADOW_ONLY",
        "rejection_reasons": reasons,
    }


def format_moti_phase51_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI calibration summary starting with 'Hi Vishesh!'."""
    platt_bss = stats.get("short_platt_bss", "n/a")
    iso_bss = stats.get("short_iso_bss", "n/a")
    status = stats.get("calibration_status", "CALIBRATION_UNAVAILABLE")
    return (
        f"Hi Vishesh! Phase 51 evaluated identity, frozen base-rate, Platt scaling, and isotonic "
        f"regression on a strict 3-way chronological split (24h SHORT Platt BSS {platt_bss}, "
        f"isotonic BSS {iso_bss}). Overall calibration status remains {status}, zero strategies "
        f"are approved, and live trading remains disabled."
    )
