"""Phase 10 deterministic tests — intelligent SL/TP exit engine & capital protection."""
from __future__ import annotations

import numpy as np

from app.crypto_futures.intelligent_exit_engine import (
    MIN_REWARD_RISK,
    SL_STRATEGY_REGISTRY,
    TP_STRATEGY_REGISTRY,
    build_causal_exit_plan,
    calculate_economic_break_even_price,
    check_liquidation_distance,
    compute_profit_giveback,
    monte_carlo_block_bootstrap,
    simulate_dynamic_exit_path,
    validate_monotonic_stop_update,
)


def test_phase10_registries_and_safety():
    assert len(SL_STRATEGY_REGISTRY) == 15
    assert len(TP_STRATEGY_REGISTRY) == 15
    assert all(r["execution_permission"] == "SHADOW_ONLY" for r in SL_STRATEGY_REGISTRY)
    assert all(r["execution_permission"] == "SHADOW_ONLY" for r in TP_STRATEGY_REGISTRY)


def test_phase10_exit_plan_and_weighted_rr_gate():
    plan = build_causal_exit_plan(symbol="BTCUSDT", direction="LONG", entry_price=100.0, atr=2.0, sl_atr_mult=1.5)
    assert plan["valid"] is True
    assert plan["initial_stop_loss"] < plan["entry_price"]
    assert plan["economic_break_even"] > plan["entry_price"]
    assert plan["weighted_gross_rr"] >= MIN_REWARD_RISK
    assert plan["execution_allowed"] is False

    bad_rr = build_causal_exit_plan(
        symbol="BTCUSDT", direction="SHORT", entry_price=100.0, atr=2.0,
        tp_r_multiples=(1.0, 1.5, 2.0), allocations=(0.5, 0.3, 0.2),
    )
    assert bad_rr["valid"] is False
    assert "WEIGHTED_RR_BELOW_MIN" in bad_rr["reason"]


def test_phase10_monotonic_stop_never_widens():
    # LONG: lowering stop MUST be blocked
    w_l = validate_monotonic_stop_update(direction="LONG", current_stop=98.0, proposed_stop=97.0, current_price=102.0)
    assert w_l["allowed"] is False and w_l["effective_stop"] == 98.0
    t_l = validate_monotonic_stop_update(direction="LONG", current_stop=98.0, proposed_stop=100.2, current_price=102.0)
    assert t_l["allowed"] is True and t_l["effective_stop"] == 100.2

    # SHORT: raising stop MUST be blocked
    w_s = validate_monotonic_stop_update(direction="SHORT", current_stop=102.0, proposed_stop=103.0, current_price=98.0)
    assert w_s["allowed"] is False and w_s["effective_stop"] == 102.0
    t_s = validate_monotonic_stop_update(direction="SHORT", current_stop=102.0, proposed_stop=99.8, current_price=98.0)
    assert t_s["allowed"] is True and t_s["effective_stop"] == 99.8


def test_phase10_economic_be_and_giveback():
    assert calculate_economic_break_even_price("LONG", 100.0, cost_bps_round_trip=15.0) > 100.0
    assert calculate_economic_break_even_price("SHORT", 100.0, cost_bps_round_trip=15.0) < 100.0
    gb = compute_profit_giveback(2.5, 1.0)
    assert gb["giveback_r"] == 1.5 and gb["giveback_pct"] == 60.0
    assert compute_profit_giveback(-0.5, -1.0)["giveback_r"] == 0.0


def test_phase10_liquidation_distance_fails_closed():
    miss = check_liquidation_distance(direction="LONG", entry_price=100.0, stop_price=95.0, liquidation_price=None)
    assert miss["status"] == "LIQUIDATION_CHECK_UNAVAILABLE" and miss["safe"] is False
    unsafe = check_liquidation_distance(direction="LONG", entry_price=100.0, stop_price=95.0, liquidation_price=94.0)
    assert unsafe["safe"] is False
    safe = check_liquidation_distance(direction="LONG", entry_price=100.0, stop_price=95.0, liquidation_price=80.0)
    assert safe["safe"] is True


def test_phase10_dynamic_exit_partial_and_monte_carlo():
    highs = np.array([100.0, 104.0, 101.0, 100.5])
    lows = np.array([100.0, 99.5, 99.8, 99.7])
    closes = np.array([100.0, 103.5, 100.2, 100.0])
    atrs = np.full(4, 1.0)
    res = simulate_dynamic_exit_path(
        direction="LONG", entry_price=100.0, initial_stop=98.0, tp1_r=1.85, tp2_r=3.0,
        highs=highs, lows=lows, closes=closes, atr_series=atrs, start_idx=1,
        policy="PARTIAL_50_50_BE", cost_bps_round_trip=15.0,
    )
    assert res["status"] == "RESOLVED"
    assert res["tp1_hit"] is True
    assert res["exit_reason"] == "BREAK_EVEN_STOP"
    assert res["net_r"] > 0.0

    mc = monte_carlo_block_bootstrap([1.8, -1.0, -1.0, 1.8, -1.0] * 10, n_sims=100, block_size=5, seed=7)
    assert mc["status"] == "OK" and mc["max_dd_r_p95"] >= mc["max_dd_r_p50"]
