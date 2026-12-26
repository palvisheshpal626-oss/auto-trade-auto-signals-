"""Phase 45: Trading Strategy Failure Forensics & Counterfactual Research tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from app.core.phase42_data_platform import count_independent_event_clusters
from app.core.phase43_learning_repair import classify_forensic_record
from app.core.phase45_strategy_forensics import (
    SAFETY_LOCK,
    calculate_breakeven_win_rate,
    classify_gross_vs_net,
    compute_cohens_d,
    evaluate_cost_stress,
    evaluate_equal_risk_position_qty,
    format_moti_phase45_summary,
)


def test_phase45_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section99_fixture_a_normal_loss() -> None:
    r = classify_gross_vs_net("LONG", entry_price=100, exit_price=98, quantity=1, total_costs="0.2")
    assert r["gross_pnl"] == "-2.0000"
    assert r["net_pnl"] == "-2.2000"
    assert r["net_label"] == "ECONOMIC_LOSS"
    assert r["cost_flipped_winner"] is False


def test_section99_fixture_b_gross_winner_economic_loser() -> None:
    r = classify_gross_vs_net("LONG", entry_price=100, exit_price=101, quantity=1, total_costs="1.2")
    assert r["gross_pnl"] == "1.0000"
    assert r["net_pnl"] == "-0.2000"
    assert r["gross_label"] == "GROSS_WIN"
    assert r["net_label"] == "ECONOMIC_LOSS"
    assert r["cost_flipped_winner"] is True


def test_section99_fixture_c_breakeven_win_rate() -> None:
    wr = calculate_breakeven_win_rate(avg_win_r=1.8, avg_abs_loss_r=1.0)
    assert abs(wr - 0.357143) < 1e-5


def test_section99_fixture_d_expired_untriggered() -> None:
    outcome, elig, _, _, _ = classify_forensic_record("MISSED_TP1_THEN_SL", -1.0, 1.1, 1.2)
    assert outcome == "NOT_TRIGGERED"
    assert elig == "EXPIRED_UNTRIGGERED"


def test_section99_fixture_e_ten_correlated_signals_one_cluster() -> None:
    ts = np.array([i * 60_000 for i in range(10)])  # 10 signals 1 minute apart
    assert len(ts) == 10
    assert count_independent_event_clusters(ts, cluster_gap_ms=4 * 3600 * 1000) == 1


def test_equal_risk_qty_and_cost_stress_and_cohens_d() -> None:
    q1 = evaluate_equal_risk_position_qty(100.0, 100.0, 98.0)
    q2 = evaluate_equal_risk_position_qty(100.0, 100.0, 95.0)
    assert q1 == 50.0
    assert q2 == 20.0

    cs = evaluate_cost_stress(np.array([0.005, -0.002, 0.0015]), base_cost=0.0010)
    assert cs["1.0x"]["win_rate"] > cs["3.0x"]["win_rate"]

    d = compute_cohens_d(np.array([1.0, 2.0, 3.0, 4.0, 5.0]), np.array([1.0, 2.0, 3.0, 4.0, 5.0]))
    assert d == 0.0


def test_moti_summary_and_all_53_reports() -> None:
    msg = format_moti_phase45_summary({
        "time_exit_n": 70,
        "time_exit_wr_pct": 45.71,
        "breakeven_wr_pct": 48.0,
        "failure_model_auc": 0.52,
    })
    assert msg.startswith("Hi Vishesh!")
    assert "70" in msg
    assert "live trading remains disabled" in msg.lower()

    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_45_*.md"))
    assert len(reports) >= 53, f"Expected >= 53 Phase 45 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"
