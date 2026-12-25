"""Phase 11 deterministic unit tests — ensemble & meta-labeling engine."""
from __future__ import annotations

import numpy as np

from app.crypto_futures.ensemble_meta_engine import (
    ENSEMBLE_METHOD_REGISTRY,
    SPECIALIST_REGISTRY,
    compute_weighted_vote,
    evaluate_meta_label_opportunity_cost,
    selective_prediction_decision,
    soft_vote_compatible_probabilities,
)


def test_phase11_registries_and_honest_typing():
    assert len(SPECIALIST_REGISTRY) == 20
    assert len(ENSEMBLE_METHOD_REGISTRY) == 15
    assert all(r["execution_permission"] == "SHADOW_ONLY" for r in SPECIALIST_REGISTRY)
    assert all(r["execution_permission"] == "SHADOW_ONLY" for r in ENSEMBLE_METHOD_REGISTRY)
    kinds = {r["name"]: r["kind"] for r in SPECIALIST_REGISTRY}
    assert kinds["TREND_INTELLIGENCE"] == "RULE_BASED_SPECIALIST"
    assert kinds["LONG_SPECIALIST"] == "TRAINED_MODEL"


def test_phase11_soft_vote_rejects_mismatched_semantics():
    preds = [
        {"model_id": "m1", "probability": 0.60, "prediction_target": "ECONOMIC_WIN", "prediction_horizon_bars": 36, "direction": "LONG"},
        {"model_id": "m2", "probability": 0.50, "prediction_target": "ECONOMIC_WIN", "prediction_horizon_bars": 36, "direction": "LONG"},
        {"model_id": "trend_score", "probability": 0.90, "prediction_target": "TREND_STRENGTH", "prediction_horizon_bars": 36, "direction": "LONG"},
        {"model_id": "short_m", "probability": 0.80, "prediction_target": "ECONOMIC_WIN", "prediction_horizon_bars": 36, "direction": "SHORT"},
    ]
    out = soft_vote_compatible_probabilities(preds, expected_target="ECONOMIC_WIN", expected_horizon_bars=36, expected_direction="LONG")
    assert out["status"] == "OK"
    assert out["used_models"] == ["m1", "m2"]
    assert abs(out["combined_probability"] - 0.55) < 1e-4
    assert out["is_calibrated"] is False
    assert out["execution_allowed"] is False


def test_phase11_weighted_vote_excludes_unavailable_and_detects_conflict():
    votes = [
        {"direction": "LONG", "weight": 1.0},
        {"direction": "SHORT", "weight": 0.8},
        {"direction": "UNAVAILABLE", "weight": 5.0},
    ]
    out = compute_weighted_vote(votes, min_active_specialists=2)
    assert out["active_count"] == 2 and out["unavailable_count"] == 1
    assert out["conflict_detected"] is True
    assert out["consensus"] == "WAIT"
    assert out["is_win_probability"] is False


def test_phase11_selective_prediction_hard_gate_precedence():
    rej = selective_prediction_decision(
        hard_gate_failures=["MIN_RR_FAILED"],
        meta_prob=0.95,
        calibration_available=True,
        expected_net_r=0.5,
    )
    assert rej["decision"] == "REJECT" and rej["execution_allowed"] is False

    abst = selective_prediction_decision(
        hard_gate_failures=[],
        meta_prob=0.70,
        calibration_available=False,
        expected_net_r=0.2,
    )
    assert abst["decision"] == "ABSTAIN" and "CALIBRATION_UNAVAILABLE" in abst["reasons"]

    ok = selective_prediction_decision(
        hard_gate_failures=[],
        meta_prob=0.65,
        meta_threshold=0.55,
        calibration_available=True,
        expected_net_r=0.12,
        prob_std=0.05,
    )
    assert ok["decision"] == "ACCEPT_SHADOW_RESEARCH" and ok["execution_allowed"] is False


def test_phase11_meta_label_opportunity_cost():
    y = np.array([1, 0, 0, 1])
    r = np.array([2.0, -1.0, -1.0, 2.0])
    ac = np.array([True, False, False, True])
    oc = evaluate_meta_label_opportunity_cost(y, r, ac)
    assert oc["wins_accepted"] == 2 and oc["losses_rejected"] == 2
    assert oc["exp_r_accepted"] == 2.0 and oc["exp_r_rejected"] == -1.0
    assert oc["coverage_pct"] == 50.0
