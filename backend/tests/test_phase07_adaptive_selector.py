"""Phase 07 deterministic tests — adaptive strategy selection & competition."""
from __future__ import annotations

import numpy as np

from app.crypto_futures.adaptive_strategy_selector import (
    MIN_REWARD_RISK,
    SELECTOR_VERSION,
    build_unified_strategy_registry,
    calculate_expected_net_r,
    check_hard_gates,
    classify_strategy_health,
    compute_reward_risk,
    run_strategy_competition,
    thompson_sample_shadow,
    wilson_ci,
)
from app.crypto_futures.strategies import STRATEGY_REGISTRY


def _synth_trend(n: int = 160, slope: float = 0.004, seed: int = 9) -> list[dict]:
    rng = np.random.default_rng(seed)
    px = 100.0
    out = []
    for i in range(n):
        ret = slope + float(rng.normal(0.0, 0.0012))
        o = px
        c = px * (1.0 + ret)
        h = max(o, c) * 1.002
        l = min(o, c) * 0.998
        out.append({"open": o, "high": h, "low": l, "close": c, "volume": 1500.0 + i * 5.0, "timestamp_utc": f"2026-01-01T{i % 24:02d}:00:00Z"})
        px = c
    return out


def test_phase07_unified_registry_no_duplicates():
    reg = build_unified_strategy_registry(use_v2_params=True)
    ids = [r["strategy_id"] for r in reg]
    assert len(ids) == len(STRATEGY_REGISTRY) == 10
    assert len(ids) == len(set(ids))
    for r in reg:
        assert r["execution_permission"] == "SHADOW_ONLY"
        assert r["implementation_status"] == "IMPLEMENTED"
        assert r["parameter_schema"].get("tp1_r", 2.0) >= MIN_REWARD_RISK


def test_phase07_wilson_ci_and_expected_net_r():
    lo, hi = wilson_ci(8, 10)
    assert lo < 0.55 and hi > 0.90  # 8/10 is wide uncertainty, NOT proof of 80%!
    assert wilson_ci(0, 0) == (0.0, 1.0)
    er = calculate_expected_net_r(p_win=0.45, avg_win_r=2.0, avg_loss_r=1.0, cost_r=0.10)
    assert abs(er - 0.25) < 1e-6


def test_phase07_hard_gates_preserve_min_rr_and_geometry():
    assert check_hard_gates(direction="LONG", entry=100.0, sl=98.0, tp1=104.0, tp2=106.0) == []
    assert compute_reward_risk("LONG", 100.0, 98.0, 104.0) == 2.0
    # R:R below 1.80 must fail
    rr_fail = check_hard_gates(direction="LONG", entry=100.0, sl=98.0, tp1=102.0, tp2=104.0)
    assert any("MIN_RR_FAILED" in f for f in rr_fail)
    # Inverted geometry must fail
    inv = check_hard_gates(direction="LONG", entry=100.0, sl=102.0, tp1=105.0, tp2=108.0)
    assert "INVALID_LONG_GEOMETRY" in inv
    # Stale data must fail
    stale = check_hard_gates(direction="SHORT", entry=100.0, sl=102.0, tp1=96.0, tp2=94.0, is_stale=True)
    assert "STALE_REQUIRED_DATA" in stale
    # Negative validated expectancy (n>=30) must fail
    neg = check_hard_gates(direction="SHORT", entry=100.0, sl=102.0, tp1=96.0, tp2=94.0, historical_exp_r=-0.12, historical_n=45)
    assert any("NEGATIVE_VALIDATED_EXPECTANCY" in f for f in neg)


def test_phase07_health_classification():
    assert classify_strategy_health(n_resolved=5, exp_r=0.9) == "INSUFFICIENT_EVIDENCE"
    assert classify_strategy_health(n_resolved=40, exp_r=-0.22) == "DEGRADED"
    assert classify_strategy_health(n_resolved=40, exp_r=-0.05) == "WATCH"
    assert classify_strategy_health(n_resolved=40, exp_r=0.18, max_dd_r=8.0) == "HEALTHY"
    assert classify_strategy_health(n_resolved=40, exp_r=0.18, data_blocked=True) == "DATA_BLOCKED"


def test_phase07_competition_runs_and_preserves_safety_locks():
    out = run_strategy_competition(symbol="BTCUSDT", timeframe="H1", candles=_synth_trend())
    assert out["version"] == SELECTOR_VERSION
    assert out["counts"]["evaluated"] == 10
    assert out["counts"]["insufficient_data"] >= 3  # derivatives/orderflow/mtf absent
    assert out["execution_allowed"] is False
    assert out["shadow_mode"] is True
    assert out["is_win_probability"] is False
    # Stale data must block immediately
    blocked = run_strategy_competition(symbol="BTCUSDT", timeframe="H1", candles=_synth_trend(), is_stale=True)
    assert blocked["actionable_status"] == "DATA_BLOCKED"
    assert blocked["selected_direction"] == "WAIT"


def test_phase07_competition_surfaces_strategy_error(monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("injected test failure")

    orig = STRATEGY_REGISTRY["CF_TREND_FOLLOWING"].evaluate_bars
    monkeypatch.setattr(STRATEGY_REGISTRY["CF_TREND_FOLLOWING"], "evaluate_bars", _boom)
    try:
        out = run_strategy_competition(symbol="ETHUSDT", timeframe="H1", candles=_synth_trend())
        assert out["counts"]["errors"] == 1
        err_cand = [c for c in out["candidates"] if c["strategy_id"] == "CF_TREND_FOLLOWING"][0]
        assert err_cand["direction"] == "STRATEGY_ERROR"
        assert err_cand["strategy_error"] == "RuntimeError"
    finally:
        monkeypatch.setattr(STRATEGY_REGISTRY["CF_TREND_FOLLOWING"], "evaluate_bars", orig)


def test_phase07_thompson_sampling_shadow_only():
    res = thompson_sample_shadow({"CF_TREND_FOLLOWING": (20.0, 10.0), "WAIT": (10.0, 10.0)}, seed=7)
    assert res["shadow_only"] is True
    assert res["execution_allowed"] is False
    assert res["selected_arm"] in ("CF_TREND_FOLLOWING", "WAIT")
