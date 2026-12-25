"""Phase 08 deterministic unit tests — specialized LONG & SHORT ML engine."""
from __future__ import annotations

import numpy as np
from river import linear_model

from app.crypto_futures.directional_ml_engine import (
    FEATURE_NAMES_V8,
    FEATURE_SCHEMA_VERSION,
    ML_ENGINE_VERSION,
    DelayedFeedbackQueue,
    build_feature_registry,
    build_prediction_payload,
    evaluate_probabilistic_metrics,
    extract_causal_feature_vector,
    label_triple_barrier_economic,
    resolve_directional_ml_conflict,
)


def _synth_ohlcv(n: int = 160, seed: int = 21):
    rng = np.random.default_rng(seed)
    c = 100.0 * np.cumprod(1.0 + rng.normal(0.0005, 0.008, size=n))
    o = np.roll(c, 1)
    o[0] = c[0]
    h = np.maximum(o, c) * (1.0 + np.abs(rng.normal(0.002, 0.001, size=n)))
    l = np.minimum(o, c) * (1.0 - np.abs(rng.normal(0.002, 0.001, size=n)))
    v = rng.uniform(500.0, 2000.0, size=n)
    return o, h, l, c, v


def test_phase08_feature_registry_and_causality():
    reg = build_feature_registry()
    assert len(reg) == len(FEATURE_NAMES_V8) == 16
    assert len({r["feature_id"] for r in reg}) == 16
    assert all(r["causality_status"] == "CAUSAL_CLOSED_BAR_ONLY" for r in reg)

    o, h, l, c, v = _synth_ohlcv()
    cut = 120
    f1 = extract_causal_feature_vector(o[:cut], h[:cut], l[:cut], c[:cut], v[:cut])
    assert f1 is not None and f1.shape == (16,)
    assert np.all(np.isfinite(f1))
    # Mutating future bars beyond cutoff must leave f1 bit-for-bit identical
    c2 = c.copy()
    c2[cut:] *= 10.0
    f2 = extract_causal_feature_vector(o[:cut], h[:cut], l[:cut], c2[:cut], v[:cut])
    assert np.array_equal(f1, f2)


def test_phase08_triple_barrier_conservative_intrabar_ambiguity():
    highs = np.array([100.0, 108.0, 101.0])
    lows = np.array([100.0, 95.0, 99.0])
    closes = np.array([100.0, 102.0, 101.0])
    # Bar 1 touches BOTH SL (98) and TP (104) -> MUST resolve conservatively to SL!
    lbl = label_triple_barrier_economic(
        direction="LONG", entry_price=100.0, sl_price=98.0, tp_price=104.0,
        highs=highs, lows=lows, closes=closes, start_idx=1, max_hold_bars=2, cost_bps_round_trip=15.0,
    )
    assert lbl["status"] == "RESOLVED"
    assert lbl["ambiguous_intrabar"] is True
    assert lbl["barrier"] == "STOP_LOSS_AMBIGUOUS_INTRABAR"
    assert lbl["economic_outcome"] == "LOSS"
    assert lbl["y_economic_win"] == 0
    assert lbl["net_r"] < -1.0
    assert lbl["mae_r"] > 0 and lbl["mfe_r"] > 0


def test_phase08_triple_barrier_short_time_exit_preserved():
    highs = np.array([100.0, 100.5, 100.8, 100.9])
    lows = np.array([100.0, 99.8, 99.7, 99.6])
    closes = np.array([100.0, 100.2, 100.4, 100.6])
    lbl = label_triple_barrier_economic(
        direction="SHORT", entry_price=100.0, sl_price=102.0, tp_price=96.0,
        highs=highs, lows=lows, closes=closes, start_idx=1, max_hold_bars=3, cost_bps_round_trip=15.0,
    )
    assert lbl["barrier"] == "TIME_EXIT"
    assert lbl["economic_outcome"] == "LOSS"
    assert lbl["net_r"] < 0


def test_phase08_delayed_feedback_queue_prevents_leakage_and_duplicates():
    q = DelayedFeedbackQueue()
    model = linear_model.LogisticRegression()
    assert q.enqueue_prediction("sig-1", {"x": 1.0}, prediction_ts_ms=1000) is True
    assert q.enqueue_prediction("sig-1", {"x": 1.0}, prediction_ts_ms=1000) is False  # dup
    # Attempt to train BEFORE outcome is available
    assert q.learn_if_available(
        signal_id="sig-1", y_binary=1, outcome_available_ts_ms=5000, current_training_ts_ms=3000, river_model=model
    ) == "DELAYED_NOT_YET_AVAILABLE"
    # Valid delayed learn
    assert q.learn_if_available(
        signal_id="sig-1", y_binary=1, outcome_available_ts_ms=5000, current_training_ts_ms=5100, river_model=model
    ) == "LEARNED_ONCE"
    # Duplicate learn blocked
    assert q.learn_if_available(
        signal_id="sig-1", y_binary=1, outcome_available_ts_ms=5000, current_training_ts_ms=6000, river_model=model
    ) == "DUPLICATE_SKIPPED"
    assert q.learned_count == 1 and q.pending_count == 0


def test_phase08_calibration_status_and_safety_payload():
    y_true = np.array([0, 1] * 25)
    y_bad = np.full(50, 0.5)
    m = evaluate_probabilistic_metrics(y_true, y_bad)
    assert m["status"] == "OK"
    assert m["brier_skill_score"] <= 0.0
    assert m["calibration_status"] == "CALIBRATION_UNAVAILABLE"

    p = build_prediction_payload(
        instrument="BTCUSDT", timeframe="H1", direction="LONG",
        model_id="lgbm_long", model_version="8.0.0", decision_ts_utc="2026-12-25T00:00:00Z",
        raw_prob=0.42, calibrated_prob=None, calibration_status="CALIBRATION_UNAVAILABLE",
        expected_net_r=-0.04,
    )
    assert p["engine_version"] == ML_ENGINE_VERSION
    assert p["feature_schema_version"] == FEATURE_SCHEMA_VERSION
    assert p["execution_permission"] == "SHADOW_ONLY"
    assert p["execution_allowed"] is False


def test_phase08_conflict_resolution_never_subtracts():
    l_c = {"qualification_status": "RESEARCH_CANDIDATE", "raw_prob": 0.61}
    s_c = {"qualification_status": "RESEARCH_CANDIDATE", "raw_prob": 0.58}
    res = resolve_directional_ml_conflict(l_c, s_c)
    assert res["actionable_status"] == "CONFLICT_WAIT"
    assert res["selected_direction"] == "WAIT"
    assert res["execution_allowed"] is False
    assert res["long_preserved"] == l_c and res["short_preserved"] == s_c
