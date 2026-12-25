"""Phase 11 — Multi-Model AI Ensemble & Independent Meta-Labeling Engine.

Strict semantic & causal guarantees:
- Honestly classifies every specialist (`RULE_BASED_SPECIALIST`, `TRAINED_MODEL`,
  `STATISTICAL_MODEL`, `UNAVAILABLE_MODEL`).
- `soft_vote_compatible_probabilities` refuses to average mismatched prediction
  targets, horizons, or directions (never mixes heuristic scores with probabilities!).
- Unavailable specialists are excluded explicitly, never treated as neutral votes.
- Voting majority can NEVER override a hard risk gate rejection.
- Safety locks preserved: `shadow_mode = True`, `live_trading_enabled = False`,
  `execution_allowed = False`, `auto_promotion_applied = False`.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

ENSEMBLE_VERSION = "cf-ensemble-meta-v11.0.0"

SPECIALIST_REGISTRY: list[dict[str, Any]] = [
    {"id": f"AI-{i:02d}", "name": name, "kind": kind, "version": "11.0.0", "execution_permission": "SHADOW_ONLY"}
    for i, (name, kind) in enumerate([
        ("TREND_INTELLIGENCE", "RULE_BASED_SPECIALIST"),
        ("MOMENTUM_INTELLIGENCE", "RULE_BASED_SPECIALIST"),
        ("REVERSAL_INTELLIGENCE", "RULE_BASED_SPECIALIST"),
        ("BREAKOUT_INTELLIGENCE", "RULE_BASED_SPECIALIST"),
        ("FALSE_BREAKOUT_INTELLIGENCE", "RULE_BASED_SPECIALIST"),
        ("PATTERN_INTELLIGENCE", "RULE_BASED_SPECIALIST"),
        ("SMC_INTELLIGENCE", "RULE_BASED_SPECIALIST"),
        ("MTF_INTELLIGENCE", "RULE_BASED_SPECIALIST"),
        ("ORDERFLOW_INTELLIGENCE", "EXTERNAL_DATA_FEATURE"),
        ("DERIVATIVES_INTELLIGENCE", "EXTERNAL_DATA_FEATURE"),
        ("VOLATILITY_INTELLIGENCE", "STATISTICAL_MODEL"),
        ("MARKET_REGIME_INTELLIGENCE", "STATISTICAL_MODEL"),
        ("LONG_SPECIALIST", "TRAINED_MODEL"),
        ("SHORT_SPECIALIST", "TRAINED_MODEL"),
        ("ENTRY_INTELLIGENCE", "RULE_BASED_SPECIALIST"),
        ("STOP_LOSS_INTELLIGENCE", "RULE_BASED_SPECIALIST"),
        ("TAKE_PROFIT_INTELLIGENCE", "RULE_BASED_SPECIALIST"),
        ("EXPECTED_RETURN_SPECIALIST", "TRAINED_MODEL"),
        ("LOSS_PREVENTION_SPECIALIST", "UNVALIDATED_RESEARCH_MODEL"),
        ("META_LABELING_INTELLIGENCE", "TRAINED_MODEL"),
    ], start=1)
]

ENSEMBLE_METHOD_REGISTRY: list[dict[str, Any]] = [
    {"id": f"ENS-{i:02d}", "name": name, "version": "11.0.0", "execution_permission": "SHADOW_ONLY", "validation_status": "RESEARCH_ONLY"}
    for i, name in enumerate([
        "MAJORITY_VOTING", "EQUAL_WEIGHTED_VOTING", "PERFORMANCE_WEIGHTED_VOTING",
        "SOFT_VOTING", "REGIME_ADAPTIVE_WEIGHTING", "STRATEGY_ADAPTIVE_WEIGHTING",
        "DIRECTION_ADAPTIVE_WEIGHTING", "TIMEFRAME_ADAPTIVE_WEIGHTING",
        "STACKING_OOF", "MIXTURE_OF_EXPERTS", "HIERARCHICAL_ENSEMBLE",
        "ONLINE_ADAPTIVE_ENSEMBLE", "BAYESIAN_MODEL_AVERAGING",
        "UNCERTAINTY_AWARE_ENSEMBLE", "SELECTIVE_PREDICTION_ENSEMBLE",
    ], start=1)
]


def soft_vote_compatible_probabilities(
    predictions: list[dict[str, Any]],
    *,
    expected_target: str = "ECONOMIC_WIN",
    expected_horizon_bars: int = 36,
    expected_direction: str = "LONG",
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Combine probabilities ONLY when target, horizon, and direction match identically."""
    compat: list[tuple[str, float, float]] = []
    rejected: list[dict[str, str]] = []
    for p in predictions:
        mid = str(p.get("model_id", "unknown"))
        prob = p.get("probability")
        if prob is None or not math.isfinite(float(prob)):
            rejected.append({"model_id": mid, "reason": "UNAVAILABLE_PROBABILITY"})
            continue
        if p.get("prediction_target") != expected_target:
            rejected.append({"model_id": mid, "reason": f"TARGET_MISMATCH({p.get('prediction_target')})"})
            continue
        if int(p.get("prediction_horizon_bars", -1)) != int(expected_horizon_bars):
            rejected.append({"model_id": mid, "reason": "HORIZON_MISMATCH"})
            continue
        if str(p.get("direction", "")).upper() != expected_direction.upper():
            rejected.append({"model_id": mid, "reason": "DIRECTION_MISMATCH"})
            continue
        w = float((weights or {}).get(mid, 1.0))
        if w <= 0:
            rejected.append({"model_id": mid, "reason": "ZERO_WEIGHT"})
            continue
        compat.append((mid, max(0.0, min(1.0, float(prob))), w))

    if not compat:
        return {
            "status": "NO_COMPATIBLE_PROBABILITIES",
            "combined_probability": None,
            "prob_std": None,
            "used_models": [],
            "rejected_models": rejected,
            "is_calibrated": False,
        }

    tot_w = sum(x[2] for x in compat)
    probs = np.array([x[1] for x in compat], dtype=np.float64)
    ws = np.array([x[2] / tot_w for x in compat], dtype=np.float64)
    mean_p = float(np.sum(ws * probs))
    std_p = float(np.sqrt(np.sum(ws * (probs - mean_p) ** 2)))
    return {
        "status": "OK",
        "combined_probability": round(mean_p, 4),
        "prob_std": round(std_p, 4),
        "used_models": [x[0] for x in compat],
        "rejected_models": rejected,
        "is_calibrated": False,  # Ensemble output must be independently calibrated!
        "execution_allowed": False,
    }


def compute_weighted_vote(
    votes: list[dict[str, Any]],
    *,
    min_active_specialists: int = 2,
) -> dict[str, Any]:
    """Weighted directional vote excluding unavailable specialists explicitly."""
    long_w = short_w = neutral_w = 0.0
    unavail = 0
    active = 0
    for v in votes:
        d = str(v.get("direction", "UNAVAILABLE")).upper()
        w = max(0.0, float(v.get("weight", 1.0)))
        if d == "UNAVAILABLE" or w <= 0:
            unavail += 1
            continue
        active += 1
        if d == "LONG":
            long_w += w
        elif d == "SHORT":
            short_w += w
        else:
            neutral_w += w

    if active < min_active_specialists:
        return {
            "status": "INSUFFICIENT_SPECIALISTS",
            "consensus": "ABSTAIN",
            "active_count": active,
            "unavailable_count": unavail,
            "vote_entropy": None,
            "conflict_detected": False,
            "is_win_probability": False,
        }

    tot = max(long_w + short_w + neutral_w, 1e-12)
    dist = [p for p in (long_w / tot, short_w / tot, neutral_w / tot) if p > 0]
    entropy = -sum(p * math.log(p) for p in dist) / math.log(3.0)
    conflict = long_w > 0 and short_w > 0 and (min(long_w, short_w) / max(long_w, short_w)) >= 0.5
    if conflict or (long_w == short_w):
        consensus = "WAIT"
    elif long_w > short_w and long_w > neutral_w:
        consensus = "LONG"
    elif short_w > long_w and short_w > neutral_w:
        consensus = "SHORT"
    else:
        consensus = "WAIT"

    return {
        "status": "OK",
        "consensus": consensus,
        "long_weight_share": round(long_w / tot, 3),
        "short_weight_share": round(short_w / tot, 3),
        "neutral_weight_share": round(neutral_w / tot, 3),
        "active_count": active,
        "unavailable_count": unavail,
        "vote_entropy": round(float(entropy), 3),
        "conflict_detected": conflict,
        "is_win_probability": False,
        "execution_allowed": False,
    }


def selective_prediction_decision(
    *,
    hard_gate_failures: list[str],
    prob_std: float | None = None,
    max_prob_std: float = 0.15,
    expected_net_r: float | None = None,
    meta_prob: float | None = None,
    meta_threshold: float = 0.55,
    calibration_available: bool = False,
    conflict_detected: bool = False,
) -> dict[str, Any]:
    """Selective prediction: ACCEPT / REJECT / ABSTAIN. Hard gates ALWAYS win."""
    if hard_gate_failures:
        return {"decision": "REJECT", "reasons": list(hard_gate_failures), "execution_allowed": False}
    if conflict_detected:
        return {"decision": "ABSTAIN", "reasons": ["SPECIALIST_DISAGREEMENT_CONFLICT"], "execution_allowed": False}
    if prob_std is not None and prob_std > max_prob_std:
        return {"decision": "ABSTAIN", "reasons": [f"EXCESSIVE_DISAGREEMENT(std={prob_std:.3f}>{max_prob_std:.3f})"], "execution_allowed": False}
    if expected_net_r is not None and expected_net_r <= 0.0:
        return {"decision": "REJECT", "reasons": [f"NEGATIVE_EXPECTED_NET_R({expected_net_r:+.4f}R)"], "execution_allowed": False}
    if not calibration_available:
        return {"decision": "ABSTAIN", "reasons": ["CALIBRATION_UNAVAILABLE"], "execution_allowed": False}
    if meta_prob is None or meta_prob < meta_threshold:
        return {"decision": "REJECT", "reasons": ["META_PROB_BELOW_THRESHOLD"], "execution_allowed": False}
    return {"decision": "ACCEPT_SHADOW_RESEARCH", "reasons": ["ALL_RESEARCH_GATES_PASSED"], "execution_allowed": False}


def evaluate_meta_label_opportunity_cost(
    y_true: np.ndarray,
    net_r: np.ndarray,
    accepted_mask: np.ndarray,
) -> dict[str, Any]:
    """Exact opportunity-cost accounting of a meta-label filter."""
    yt = np.asarray(y_true, dtype=np.int32)
    ra = np.asarray(net_r, dtype=np.float64)
    ac = np.asarray(accepted_mask, dtype=bool)
    rej = ~ac
    n = max(int(yt.size), 1)
    return {
        "total_candidates": int(yt.size),
        "accepted_count": int(np.sum(ac)),
        "rejected_count": int(np.sum(rej)),
        "coverage_pct": round(float(np.sum(ac)) / n * 100.0, 2),
        "wins_accepted": int(np.sum(yt[ac] == 1)),
        "losses_accepted": int(np.sum(yt[ac] == 0)),
        "wins_rejected": int(np.sum(yt[rej] == 1)),
        "losses_rejected": int(np.sum(yt[rej] == 0)),
        "exp_r_all": round(float(np.mean(ra)), 4) if yt.size else 0.0,
        "exp_r_accepted": round(float(np.mean(ra[ac])), 4) if np.any(ac) else 0.0,
        "exp_r_rejected": round(float(np.mean(ra[rej])), 4) if np.any(rej) else 0.0,
        "total_r_accepted": round(float(np.sum(ra[ac])), 2) if np.any(ac) else 0.0,
        "total_r_rejected": round(float(np.sum(ra[rej])), 2) if np.any(rej) else 0.0,
    }
