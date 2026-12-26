"""Phase 53: Continuous Prospective Market Validation & Campaign Controller tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np

from app.core.phase42_data_platform import count_independent_event_clusters
from app.core.phase43_learning_repair import classify_forensic_record
from app.core.phase49_ensemble_qualification import qualify_master_signal
from app.core.phase52_validation_mc import evaluate_trade_series_r
from app.core.phase53_prospective_campaign import (
    SAFETY_LOCK,
    create_and_freeze_campaign,
    format_moti_phase53_summary,
    is_prospective_evidence,
    qualify_challenger_profitability,
    verify_campaign_integrity,
)
from app.core.prospective_learning_engine import enqueue_learning_event


def test_phase53_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section85_fixtures_a_and_b_profitability() -> None:
    a = evaluate_trade_series_r(np.array([1.80] * 60 + [-1.00] * 40))
    assert a["win_rate"] == 0.60 and a["expectancy_r"] == 0.68 and a["profit_factor"] == 2.7
    assert qualify_challenger_profitability(a["win_rate"], a["expectancy_r"], a["profit_factor"])["qualified"] is True

    b = evaluate_trade_series_r(np.array([0.20] * 80 + [-1.00] * 20))
    assert b["win_rate"] == 0.80 and b["expectancy_r"] == -0.04 and b["profit_factor"] == 0.8
    assert qualify_challenger_profitability(b["win_rate"], b["expectancy_r"], b["profit_factor"])["qualified"] is False


def test_section85_fixtures_c_and_d_delayed_exactly_once() -> None:
    conn = sqlite3.connect(":memory:")
    pend = enqueue_learning_event(conn, "o1", "c1", "m1", "f1", outcome_available_ms=14_400_000, now_ms=10_000_000)
    assert pend["status"] == "LEARNING_PENDING"
    dup = enqueue_learning_event(conn, "o1", "c1", "m1", "f1", outcome_available_ms=14_400_000, now_ms=15_000_000)
    assert dup["status"] == "DUPLICATE_BLOCKED"
    assert conn.execute("SELECT COUNT(*) FROM p35_learning_events").fetchone()[0] == 1
    conn.close()


def test_section85_fixtures_e_and_i_campaign_isolation_and_integrity() -> None:
    day10 = 10 * 86_400_000
    day9 = 9 * 86_400_000
    assert is_prospective_evidence(day9, day10) is False
    assert is_prospective_evidence(day10, day10) is True

    conn = sqlite3.connect(":memory:")
    c = create_and_freeze_campaign(
        conn, "camp-1", "EXPLORATORY_SHADOW", day10, "abc123", "m-v1", "s-v1", {"min_rr": 1.80},
    )
    assert c["created"] is True
    assert verify_campaign_integrity(conn, "camp-1", "m-v1", "s-v1")["valid"] is True
    bad = verify_campaign_integrity(conn, "camp-1", "m-v2-tampered", "s-v1")
    assert bad["valid"] is False and bad["reason"] == "MODEL_VERSION_MODIFIED_AFTER_FREEZE"
    conn.close()


def test_section85_fixtures_f_g_h_j() -> None:
    assert count_independent_event_clusters(np.array([i * 1000 for i in range(100)]), 4 * 3600 * 1000) == 1
    g = qualify_master_signal(
        "BTCUSDT", "BULLISH", "LONG", strategy_validated=True, model_eligible=True,
        calibration_valid=False, raw_model_score=0.70, expected_net_r=0.3, reward_risk=2.0, m18_risk_approved=True,
    )
    assert g["final_signal"] == "WAIT"
    h_out, _, _, _, _ = classify_forensic_record("MISSED_TP2_WIN", 2.0, 0.2, 2.1)
    assert h_out == "NOT_TRIGGERED"
    assert qualify_challenger_profitability(0.75, -0.05, 0.90)["qualified"] is False


def test_moti_summary_and_all_46_reports() -> None:
    msg = format_moti_phase53_summary({"campaign_id": "p53-v1", "campaign_type": "EXPLORATORY_SHADOW", "new_immutable_snapshots": 5})
    assert msg.startswith("Hi Vishesh!")
    assert "MANUAL_SIGNAL_NOT_READY" in msg
    assert "live trading remains disabled" in msg.lower()

    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_53_*.md"))
    assert len(reports) >= 46, f"Expected >= 46 Phase 53 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"
