"""Phase 49: Advanced AI Ensemble, Meta-Labeling & Master Signal Qualification (non-executing).

Extends Phase 01-48 research, scanner, and risk infrastructure without duplicating
M18 Risk Firewall, M19 Execution, or M21 Continuous Learning.

Provides:
- Exact veto/loss-rejection metrics (`evaluate_veto_metrics`).
- Duplicate evidence provenance deduplication (`count_independent_evidence_groups`).
- Master signal state contract (`qualify_master_signal`) enforcing ALL mandatory gates
  without averaging failures, and preserving `directional_bias` / `candidate_direction` on WAIT.
- Separate manual signal readiness gate (`evaluate_manual_signal_readiness`).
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

PHASE49_VERSION = "cf-ensemble-qualification-v49.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}


def evaluate_veto_metrics(
    baseline_winners: int,
    baseline_losers: int,
    rejected_winners: int,
    rejected_losers: int,
) -> dict[str, Any]:
    """Compute exact winner retention, loss rejection recall, coverage, and retained WR."""
    bw = int(baseline_winners)
    bl = int(baseline_losers)
    rw = int(rejected_winners)
    rl = int(rejected_losers)
    tot = bw + bl
    ret_w = bw - rw
    ret_l = bl - rl
    ret_tot = ret_w + ret_l
    if tot <= 0 or ret_w < 0 or ret_l < 0:
        raise ValueError("Invalid veto counts")
    return {
        "baseline_total": tot,
        "retained_winners": ret_w,
        "retained_losers": ret_l,
        "retained_total": ret_tot,
        "retained_win_rate": round(ret_w / max(1, ret_tot), 6),
        "winner_retention": round(ret_w / max(1, bw), 6),
        "loss_rejection_recall": round(rl / max(1, bl), 6),
        "opportunity_coverage": round(ret_tot / max(1, tot), 6),
    }


def calc_expectancy_r(p_win: float, avg_win_r: float, avg_abs_loss_r: float) -> float:
    """Binary economic expectancy in R: p_win * W - (1 - p_win) * |L|."""
    pw = float(p_win)
    return round(pw * float(avg_win_r) - (1.0 - pw) * abs(float(avg_abs_loss_r)), 6)


def count_independent_evidence_groups(model_sources: list[dict[str, str]]) -> int:
    """Count distinct independent provenance groups (prevents 10 clones = 10 confirmations)."""
    groups = {str(m.get("source_group", "")).strip().upper() for m in model_sources if str(m.get("source_group", "")).strip()}
    return len(groups)


def qualify_master_signal(
    symbol: str,
    directional_bias: str,
    candidate_direction: str,
    strategy_validated: bool,
    model_eligible: bool,
    calibration_valid: bool,
    raw_model_score: float | None,
    expected_net_r: float | None,
    reward_risk: float | None,
    m18_risk_approved: bool,
    manual_signal_ready: bool = False,
    min_rr: float = 1.80,
) -> dict[str, Any]:
    """Master signal qualification enforcing ALL mandatory gates (zero averaging)."""
    bias = directional_bias.upper()
    cdir = candidate_direction.upper()
    reasons: list[str] = []

    if not strategy_validated:
        reasons.append("NO_VALIDATED_STRATEGY")
    if not model_eligible:
        reasons.append("NO_VALIDATED_MODEL")
    if not calibration_valid:
        reasons.append("CALIBRATION_UNAVAILABLE")
    if expected_net_r is None or not math.isfinite(expected_net_r) or expected_net_r <= 0.0:
        reasons.append("NEGATIVE_EXPECTED_VALUE")
    if reward_risk is None or not math.isfinite(reward_risk) or reward_risk < min_rr:
        reasons.append("INSUFFICIENT_REWARD_RISK")
    if not m18_risk_approved:
        reasons.append("RISK_LIMIT_EXCEEDED")
    if not manual_signal_ready:
        reasons.append("MANUAL_SIGNAL_READINESS_PENDING")

    cal_prob = round(float(raw_model_score), 6) if (calibration_valid and raw_model_score is not None and 0.0 <= float(raw_model_score) <= 1.0) else None
    if reasons:
        final_sig = "WAIT"
        econ_qual = "REJECTED" if ("NEGATIVE_EXPECTED_VALUE" in reasons or "NO_VALIDATED_STRATEGY" in reasons) else "PENDING"
    else:
        final_sig = "BUY" if cdir == "LONG" else ("SELL" if cdir == "SHORT" else "WAIT")
        econ_qual = "PASSED"

    return {
        "symbol": symbol.upper(),
        "directional_bias": bias,
        "candidate_direction": cdir,
        "economic_qualification": econ_qual,
        "risk_qualification": "PASSED" if m18_risk_approved else "REJECTED",
        "calibrated_probability": cal_prob,
        "final_signal": final_sig,
        "execution_authorization": "SHADOW_ONLY_NO_LIVE_ORDERS",
        "rejection_reasons": reasons,
    }


def evaluate_manual_signal_readiness(
    strategy_validated: bool,
    calibration_valid: bool,
    prospective_independent_n: int,
    independent_review_approved: bool,
    legal_review_completed: bool,
) -> dict[str, Any]:
    """Strict manual real-money signal readiness gate (separate from automated execution)."""
    blockers: list[str] = []
    if not strategy_validated:
        blockers.append("ZERO_VALIDATED_COST_ROBUST_STRATEGIES")
    if not calibration_valid:
        blockers.append("CALIBRATED_PROBABILITY_UNAVAILABLE")
    if int(prospective_independent_n) < 100:
        blockers.append(f"PROSPECTIVE_EVENTS_{int(prospective_independent_n)}_LT_100")
    if not independent_review_approved:
        blockers.append("INDEPENDENT_REVIEW_PENDING")
    if not legal_review_completed:
        blockers.append("LEGAL_REGULATORY_REVIEW_INDIA_PENDING")
    return {
        "status": "MANUAL_SIGNAL_READY" if not blockers else "MANUAL_SIGNAL_NOT_READY",
        "approved_manual_signals_allowed": len(blockers) == 0,
        "blockers": blockers,
    }


def format_moti_phase49_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    stack_auc = stats.get("stacking_auc_short", "n/a")
    readiness = stats.get("manual_readiness_status", "MANUAL_SIGNAL_NOT_READY")
    return (
        f"Hi Vishesh! Phase 49 evaluated equal-weight, performance-weighted, and out-of-fold stacking "
        f"ensembles plus LightGBM meta-labeling (24h SHORT stacking AUC {stack_auc}). "
        f"Manual signal readiness remains {readiness} with 0 approved BUY/SELL signals, "
        f"and live trading remains disabled."
    )
