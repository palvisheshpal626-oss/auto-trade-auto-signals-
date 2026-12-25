"""Phase 24 AI Loss Prediction & Trade Veto Engine.

Version: cf-loss-prediction-v24.0.0

Evaluates calibrated probability of a negative net economic outcome and
applies selective veto rules WITHOUT ever overwriting the analytical
direction (`BUY` / `SELL` / `WAIT`) or promoting unvalidated models.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

LOSS_PREDICTION_VERSION = "cf-loss-prediction-v24.0.0"

VETO_REASONS = frozenset(
    {
        "HIGH_VALIDATED_LOSS_PROBABILITY",
        "NEGATIVE_EXPECTED_NET_RETURN",
        "EXCESSIVE_EXPECTED_ADVERSE_EXCURSION",
        "FALSE_BREAKOUT_RISK",
        "MARKET_REGIME_CONFLICT",
        "LIQUIDITY_RISK",
        "PORTFOLIO_CONCENTRATION",
        "CAPITAL_PROTECTION_ACTIVE",
        "UNVALIDATED_MODEL",
        "INSUFFICIENT_DATA",
    }
)


def evaluate_trade_veto(
    *,
    direction: str,
    validated_loss_probability: float | None,
    expected_net_return: float | None,
    protection_new_entries_allowed: bool = True,
    max_allowed_loss_prob: float = 0.55,
    model_validated: bool = False,
    expected_adverse_excursion_r: float | None = None,
    max_allowed_mae_r: float = 1.5,
) -> dict[str, Any]:
    """Keep analytical `direction` intact while independently computing veto/qualification."""
    dir_norm = direction.upper().strip()
    reasons: list[str] = []

    if dir_norm not in ("BUY", "SELL", "LONG", "SHORT"):
        return {
            "direction": dir_norm,
            "qualification": "WAIT",
            "vetoed": False,
            "execution_allowed": False,
            "reasons": ["NO_DIRECTIONAL_SETUP"],
        }

    if not protection_new_entries_allowed:
        reasons.append("CAPITAL_PROTECTION_ACTIVE")
    if not model_validated or validated_loss_probability is None:
        reasons.append("UNVALIDATED_MODEL")
    elif validated_loss_probability > max_allowed_loss_prob:
        reasons.append("HIGH_VALIDATED_LOSS_PROBABILITY")

    if expected_net_return is None:
        reasons.append("INSUFFICIENT_DATA")
    elif expected_net_return <= 0.0:
        reasons.append("NEGATIVE_EXPECTED_NET_RETURN")

    if expected_adverse_excursion_r is not None and expected_adverse_excursion_r > max_allowed_mae_r:
        reasons.append("EXCESSIVE_EXPECTED_ADVERSE_EXCURSION")

    vetoed = len(reasons) > 0
    return {
        "direction": dir_norm,
        "qualification": "REJECTED" if vetoed else "RESEARCH_CANDIDATE",
        "vetoed": vetoed,
        "execution_allowed": False,
        "validated_loss_probability": validated_loss_probability,
        "expected_net_return": expected_net_return,
        "reasons": reasons,
    }


def compute_loss_classifier_metrics(
    y_true_loss: list[int],
    y_prob_loss: list[float],
    net_rs: list[float],
    *,
    veto_threshold: float = 0.55,
) -> dict[str, Any]:
    """Evaluate binary loss prediction (1=loss, 0=win/be) and economic veto impact."""
    n = len(y_true_loss)
    if n < 10 or len(y_prob_loss) != n or len(net_rs) != n:
        return {"status": "INSUFFICIENT_DATA", "n": n}

    y = np.asarray(y_true_loss, dtype=np.float64)
    p = np.clip(np.asarray(y_prob_loss, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    r = np.asarray(net_rs, dtype=np.float64)

    base_rate = float(np.mean(y))
    brier = float(np.mean((p - y) ** 2))
    brier_ref = float(base_rate * (1.0 - base_rate))
    bss = (1.0 - brier / brier_ref) if brier_ref > 1e-12 else 0.0
    log_loss = float(-np.mean(y * np.log(p) + (1.0 - y) * np.log(1.0 - p)))

    vetoed = p >= veto_threshold
    accepted = ~vetoed
    tp_prevented = int(np.sum(vetoed & (y == 1)))
    fp_missed_wins = int(np.sum(vetoed & (y == 0)))
    fn_accepted_losses = int(np.sum(accepted & (y == 1)))
    tn_kept_wins = int(np.sum(accepted & (y == 0)))

    prec = tp_prevented / max(1, tp_prevented + fp_missed_wins)
    rec = tp_prevented / max(1, tp_prevented + fn_accepted_losses)

    base_exp = float(np.mean(r))
    acc_exp = float(np.mean(r[accepted])) if np.any(accepted) else None
    acc_wr = float(np.mean(r[accepted] > 0.0) * 100.0) if np.any(accepted) else None
    base_wr = float(np.mean(r > 0.0) * 100.0)

    return {
        "status": "COMPLETED",
        "n": n,
        "loss_base_rate": round(base_rate, 4),
        "brier_score": round(brier, 5),
        "brier_skill_score": round(bss, 5),
        "log_loss": round(log_loss, 5),
        "veto_threshold": veto_threshold,
        "true_losses_prevented": tp_prevented,
        "profitable_incorrectly_rejected": fp_missed_wins,
        "losses_accepted": fn_accepted_losses,
        "wins_retained": tn_kept_wins,
        "loss_precision": round(prec, 4),
        "loss_recall": round(rec, 4),
        "accepted_count": int(np.sum(accepted)),
        "rejected_count": int(np.sum(vetoed)),
        "coverage_pct": round(float(np.mean(accepted) * 100.0), 2),
        "baseline_win_rate_pct": round(base_wr, 2),
        "accepted_win_rate_pct": round(acc_wr, 2) if acc_wr is not None else None,
        "baseline_expectancy_r": round(base_exp, 4),
        "accepted_expectancy_r": round(acc_exp, 4) if acc_exp is not None else None,
        "expectancy_delta_r": round(acc_exp - base_exp, 4) if acc_exp is not None else None,
    }
