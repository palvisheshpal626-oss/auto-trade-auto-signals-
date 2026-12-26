"""Phase 52: Independent Backtesting, Block-Bootstrap Monte Carlo & Certification tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from app.core.phase42_data_platform import count_independent_event_clusters, label_triple_barrier
from app.core.phase52_validation_mc import (
    SAFETY_LOCK,
    calc_max_drawdown,
    certify_strategy_gate,
    check_net_rr_from_gross_r,
    evaluate_trade_series_r,
    format_moti_phase52_summary,
    run_block_bootstrap_mc,
)
from app.core.phase48_multi_horizon_ai import calc_candidate_expected_r


def test_phase52_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section100_fixture_a_60pct_profitable() -> None:
    r = np.array([1.80] * 60 + [-1.00] * 40)
    m = evaluate_trade_series_r(r)
    assert m["win_rate"] == 0.60
    assert m["total_r"] == 68.0
    assert m["expectancy_r"] == 0.68
    assert m["profit_factor"] == 2.7


def test_section100_fixture_b_80pct_unprofitable() -> None:
    r = np.array([0.20] * 80 + [-1.00] * 20)
    m = evaluate_trade_series_r(r)
    assert m["win_rate"] == 0.80
    assert m["total_r"] == -4.0
    assert m["expectancy_r"] == -0.04
    assert m["profit_factor"] == 0.8


def test_section100_fixture_c_max_drawdown() -> None:
    dd = calc_max_drawdown(np.array([1000, 1100, 990, 1200, 900, 1300]))
    assert dd["max_dd_abs"] == 300.0
    assert dd["max_dd_pct"] == 0.25


def test_section100_fixture_d_permutation_preserves_total() -> None:
    base = np.array([2.0, -1.0, 1.0, -1.0])
    perm = np.array([-1.0, -1.0, 2.0, 1.0])
    assert evaluate_trade_series_r(base)["total_r"] == 1.0
    assert evaluate_trade_series_r(perm)["total_r"] == 1.0


def test_section100_fixture_e_net_rr_fails_1_80() -> None:
    r = check_net_rr_from_gross_r(2.0, -1.0, 0.10, min_rr=1.80)
    assert r["accepted"] is False
    assert r["net_win_r"] == 1.9
    assert r["net_loss_r"] == 1.1
    assert abs(r["net_rr"] - 1.9 / 1.1) < 1e-5


def test_section100_fixture_f_fill_prob_expectancy() -> None:
    assert calc_candidate_expected_r(0.50, 0.40, 0.0) == 0.20


def test_section100_fixture_g_ambiguous_intrabar() -> None:
    amb = label_triple_barrier("LONG", 100.0, 98.0, 104.0, np.array([105.0]), np.array([97.0]), np.array([101.0]))
    assert amb["label"] == "AMBIGUOUS"


def test_section100_fixture_h_contaminated_holdout_rejected() -> None:
    c = certify_strategy_gate(
        protected_dataset_inspected_for_tuning=True,
        independent_expectancy_r=0.5, cost_2x_expectancy_r=0.3,
        independent_n=100, calibration_valid=True,
    )
    assert c["certified"] is False
    assert "PROTECTED_DATASET_CONTAMINATED" in c["blockers"]


def test_section100_fixture_i_100_correlated_signals() -> None:
    ts = np.array([i * 1000 for i in range(100)])
    assert count_independent_event_clusters(ts, cluster_gap_ms=4 * 3600 * 1000) == 1


def test_section100_fixture_j_mc_reproducible() -> None:
    arr = np.array([1.2, -1.0, 0.5, -1.0, 1.8, -0.5, 0.9, -1.0, 2.0, -1.0])
    m1 = run_block_bootstrap_mc(arr, n_sims=500, block_len=3, seed=123)
    m2 = run_block_bootstrap_mc(arr, n_sims=500, block_len=3, seed=123)
    assert m1 == m2
    assert m1["status"] == "OK"


def test_moti_summary_and_all_58_reports() -> None:
    msg = format_moti_phase52_summary({"mc_n_sims": 5000, "mc_prob_negative_pct": 55.2, "certified_count": 0})
    assert msg.startswith("Hi Vishesh!")
    assert "5000" in msg
    assert "live trading remains disabled" in msg.lower()

    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_52_*.md"))
    assert len(reports) >= 58, f"Expected >= 58 Phase 52 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"
