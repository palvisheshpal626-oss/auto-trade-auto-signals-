"""Phase 15 deterministic tests — continuous self-learning & loss prevention."""
from __future__ import annotations

import numpy as np

from app.crypto_futures.self_learning_engine import (
    LOSS_ROOT_CAUSE_TAXONOMY,
    IdempotentLearningLedger,
    check_anti_martingale_guard,
    classify_loss_attribution,
    compute_psi_drift,
    make_learning_event_id,
)


def test_phase15_exactly_once_and_delayed_feedback():
    eid1 = make_learning_event_id(source="PROSPECTIVE_SHADOW", trade_id="t-1")
    eid2 = make_learning_event_id(source="PROSPECTIVE_SHADOW", trade_id="t-1")
    assert eid1 == eid2

    led = IdempotentLearningLedger()
    calls = []
    assert led.process_event(event_id=eid1, outcome_available_ts_ms=5000, learning_ts_ms=3000, source="PROSPECTIVE_SHADOW", apply_fn=lambda: calls.append(1)) == "FUTURE_OUTCOME_REJECTED"
    assert led.process_event(event_id=eid1, outcome_available_ts_ms=5000, learning_ts_ms=5000, source="PROSPECTIVE_SHADOW", apply_fn=lambda: calls.append(1)) == "LEARNED_ONCE"
    assert led.process_event(event_id=eid1, outcome_available_ts_ms=5000, learning_ts_ms=6000, source="PROSPECTIVE_SHADOW", apply_fn=lambda: calls.append(1)) == "DUPLICATE_SKIPPED"
    assert len(calls) == 1 and led.duplicates_prevented == 1 and led.future_rejected == 1


def test_phase15_psi_drift_detection():
    rng = np.random.default_rng(7)
    ref = rng.normal(0.0, 1.0, size=400)
    same = rng.normal(0.0, 1.0, size=400)
    shifted = rng.normal(1.5, 1.2, size=400)
    assert compute_psi_drift(ref, same)["status"] == "STABLE"
    assert compute_psi_drift(ref, shifted)["status"] == "DRIFT_DETECTED"


def test_phase15_loss_attribution_and_anti_martingale():
    assert "COST_DRAG" in LOSS_ROOT_CAUSE_TAXONOMY
    assert classify_loss_attribution(gross_r=0.05, net_r=-0.08)["primary_cause"] == "COST_DRAG"
    assert classify_loss_attribution(gross_r=-1.0, net_r=-1.1, data_stale=True)["evidence_strength"] == "CONFIRMED_DEFECT"
    assert classify_loss_attribution(gross_r=-1.0, net_r=-1.1)["primary_cause"] == "NORMAL_EXPECTED_LOSS"

    assert check_anti_martingale_guard(prev_risk_pct=0.01, proposed_risk_pct=0.02, recent_consecutive_losses=3)["allowed"] is False
    assert check_anti_martingale_guard(prev_risk_pct=0.01, proposed_risk_pct=0.005, recent_consecutive_losses=3)["allowed"] is True
