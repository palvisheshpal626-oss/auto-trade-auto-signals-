"""Deterministic Phase 34 tests: freezing, causal simulator, ambiguity, MC, DSR, certification, MOTI."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.core.independent_validation_engine import (
    INDEP_VALIDATION_VERSION,
    SAFETY_LOCK,
    certify_strategy,
    classify_economic_outcome,
    compute_deflated_sharpe,
    compute_walk_forward_efficiency,
    evaluate_profit_concentration,
    format_moti_validation_summary,
    freeze_strategy_candidate,
    run_block_bootstrap_monte_carlo,
    simulate_bar_trades,
    summarize_trades,
)


def _synth_bars(n: int = 80) -> pd.DataFrame:
    base = np.full(n, 100.0)
    return pd.DataFrame(
        {
            "open": base,
            "high": base + 1.0,
            "low": base - 1.0,
            "close": base + 0.2,
        }
    )


def test_freeze_hash_and_outcome_classification():
    f1 = freeze_strategy_candidate("EMA_TREND_LONG", "v1.0.0", {"sl": 0.015}, "ds1", "abc123")
    f2 = freeze_strategy_candidate("EMA_TREND_LONG", "v1.0.0", {"sl": 0.015}, "ds1", "abc123")
    f3 = freeze_strategy_candidate("EMA_TREND_LONG", "v1.0.0", {"sl": 0.020}, "ds1", "abc123")
    assert f1["config_hash"] == f2["config_hash"]
    assert f1["config_hash"] != f3["config_hash"]
    assert f1["execution_allowed"] is False

    assert classify_economic_outcome(0.01) == "WIN"
    assert classify_economic_outcome(-0.01) == "LOSS"
    assert classify_economic_outcome(0.0) == "BREAK_EVEN"
    assert classify_economic_outcome(None) == "UNRESOLVED"


def test_causal_simulator_and_intrabar_ambiguity():
    df = _synth_bars(40)
    # Force bar 6 to breach BOTH SL (98.5) and TP (102.7)
    df.loc[6, "low"] = 97.0
    df.loc[6, "high"] = 104.0
    sig = np.zeros(len(df), dtype=int)
    sig[5] = 1  # enters at bar 6 open = 100.0

    pess = simulate_bar_trades(df, sig, stop_pct=0.015, target_pct=0.027, max_hold_bars=10, round_trip_cost_bps=10.0, ambiguous_policy="PESSIMISTIC_SL_FIRST")
    opt = simulate_bar_trades(df, sig, stop_pct=0.015, target_pct=0.027, max_hold_bars=10, round_trip_cost_bps=10.0, ambiguous_policy="OPTIMISTIC_TP_FIRST")
    assert len(pess) == 1 and len(opt) == 1
    assert pess[0]["entry_idx"] == 6
    assert pess[0]["ambiguous"] is True
    assert pess[0]["exit_reason"] == "AMBIGUOUS_SL_FIRST"
    assert opt[0]["exit_reason"] == "AMBIGUOUS_TP_FIRST"
    assert pess[0]["net_ret"] < 0.0 < opt[0]["net_ret"]


def test_metrics_mc_dsr_certification_and_moti():
    rs = np.array([1.7, -1.0, -1.0, 1.7, 0.4, -1.0, 1.7, -1.0, -1.0, 0.8] * 12, dtype=float)
    mc1 = run_block_bootstrap_monte_carlo(rs, initial_equity=500.0, risk_per_trade_frac=0.01, n_scenarios=200, block_size=4, seed=42)
    mc2 = run_block_bootstrap_monte_carlo(rs, initial_equity=500.0, risk_per_trade_frac=0.01, n_scenarios=200, block_size=4, seed=42)
    assert mc1 == mc2
    assert mc1["terminal_equity_p05"] <= mc1["terminal_equity_p50"] <= mc1["terminal_equity_p95"]

    dsr = compute_deflated_sharpe(rs, n_trials=8)
    assert dsr["n"] == len(rs)
    assert 0.0 <= dsr["dsr"] <= 1.0

    assert compute_walk_forward_efficiency(0.0, 0.1) is None
    assert compute_walk_forward_efficiency(0.2, 0.1) == pytest.approx(0.5)

    # Zero-trade summary guard
    empty = summarize_trades([])
    assert empty["trade_count"] == 0 and empty["win_rate"] is None

    # Mandatory gate cannot be bypassed
    fail_cert = certify_strategy({"trade_count": 300, "mean_r": 0.05, "profit_factor": 1.1, "max_drawdown_r": 12.0}, cost_2x_exp=-0.02)
    assert fail_cert["status"] == "INDEPENDENT_VALIDATION_FAILED"
    assert fail_cert["demo_eligible"] is False

    pass_cert = certify_strategy({"trade_count": 300, "mean_r": 0.12, "profit_factor": 1.35, "max_drawdown_r": 10.0}, cost_2x_exp=0.04)
    assert pass_cert["status"] == "PROSPECTIVE_PENDING"
    assert pass_cert["demo_eligible"] is False

    conc = evaluate_profit_concentration([{"r_multiple": 2.0}, {"r_multiple": 1.0}, {"r_multiple": -1.0}])
    assert conc["ex_top1_r"] == 0.0

    msg = format_moti_validation_summary({"total_strategies_tested": 8, "passed_count": 0, "best_strategy_label": "RSI_MEAN_REVERSION_SHORT"})
    assert msg.startswith("Hi Vishesh!")
    assert "disabled" in msg.lower()
    assert INDEP_VALIDATION_VERSION.startswith("cf-indep-validation-v34")
    assert SAFETY_LOCK["live_trading_enabled"] is False
