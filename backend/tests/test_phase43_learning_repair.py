"""Phase 43: Learning Backlog, Economic Settlement Repair & Trade Forensics tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.core.phase43_learning_repair import (
    SAFETY_LOCK,
    classify_forensic_record,
    format_moti_phase43_summary,
    is_valid_lifecycle_transition,
    record_settlement_correction,
    run_phase43_backlog_settlement_and_forensics,
    settle_linear_trade,
    settle_partial_exit_trade,
)
from app.core.prospective_learning_engine import enqueue_learning_event


def test_phase43_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section90_fixture_a_linear_long() -> None:
    r = settle_linear_trade("LONG", entry_price=100, exit_price=110, quantity=2, contract_multiplier=1, total_costs=1)
    assert r["gross_pnl"] == "20.0000"
    assert r["net_pnl"] == "19.0000"
    assert r["outcome"] == "WIN"


def test_section90_fixture_b_linear_short() -> None:
    r = settle_linear_trade("SHORT", entry_price=100, exit_price=110, quantity=2, contract_multiplier=1, total_costs=1)
    assert r["gross_pnl"] == "-20.0000"
    assert r["net_pnl"] == "-21.0000"
    assert r["outcome"] == "LOSS"


def test_section90_fixture_c_expired_untriggered() -> None:
    outcome, elig, _, ev_lvl, _ = classify_forensic_record("MISSED_SL_LOSS", -1.01, 1.2, 0.5)
    assert outcome == "NOT_TRIGGERED"
    assert elig == "EXPIRED_UNTRIGGERED"
    assert ev_lvl == "VERIFIED"


def test_section90_fixture_d_ambiguous_fallback() -> None:
    outcome, elig, _, _, _ = classify_forensic_record("UNKNOWN_INTRABAR", None, None, None)
    assert outcome == "AMBIGUOUS"
    assert elig == "AMBIGUOUS_PRICE_PATH"


def test_section90_fixture_e_exactly_once_three_times() -> None:
    conn = sqlite3.connect(":memory:")
    r1 = enqueue_learning_event(conn, "out-1", "consumer-a", "v1", "f1", outcome_available_ms=1000, now_ms=2000)
    r2 = enqueue_learning_event(conn, "out-1", "consumer-a", "v1", "f1", outcome_available_ms=1000, now_ms=2000)
    r3 = enqueue_learning_event(conn, "out-1", "consumer-a", "v1", "f1", outcome_available_ms=1000, now_ms=2000)
    assert r1["status"] == "LEARNING_ELIGIBLE"
    assert r2["status"] == "DUPLICATE_BLOCKED"
    assert r3["status"] == "DUPLICATE_BLOCKED"
    cnt = conn.execute("SELECT COUNT(*) FROM p35_learning_events").fetchone()[0]
    assert cnt == 1
    conn.close()


def test_section90_fixture_f_partial_exit() -> None:
    r = settle_partial_exit_trade("LONG", entry_price=100, exits=[(1, 110), (1, 95)], contract_multiplier=1, total_costs=1)
    assert r["closed_quantity"] == "2"
    assert r["gross_pnl"] == "5.0000"
    assert r["net_pnl"] == "4.0000"
    assert r["outcome"] == "WIN"


def test_lifecycle_transitions_and_funding_net_r() -> None:
    assert is_valid_lifecycle_transition("CREATED", "WAITING_FOR_ENTRY") is True
    assert is_valid_lifecycle_transition("SETTLED", "ACTIVE") is False
    r = settle_linear_trade("LONG", 100, 105, 2, 1, total_costs=1, funding_received=2, initial_risk_amount=10)
    assert r["net_pnl"] == "11.0000"
    assert r["net_r"] == 1.1


def test_backlog_idempotency_and_correction_preservation() -> None:
    conn = sqlite3.connect(":memory:")
    conn.execute("""
        CREATE TABLE cf_expired_signal_settlements (
            signal_id TEXT PRIMARY KEY, instrument TEXT, timeframe TEXT, direction TEXT,
            strategy_id TEXT, settlement_status TEXT, gross_r REAL, net_r_1x REAL,
            net_r_2x REAL, mae_r REAL, mfe_r REAL, exit_timestamp_utc TEXT, settled_at_utc TEXT
        )
    """)
    conn.executemany(
        "INSERT INTO cf_expired_signal_settlements VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            ("s1", "BTCUSDT", "M15", "LONG", "MOM", "MISSED_SL_LOSS", -1.0, -1.01, -1.02, 1.5, 0.3, "2026-12-23T08:00:00+00:00", "2026-12-23T16:00:00+00:00"),
            ("s2", "ETHUSDT", "M15", "SHORT", "MTF", "TIME_EXIT_PROFIT", 0.9, 0.85, 0.80, 0.2, 1.1, "2026-12-23T09:00:00+00:00", "2026-12-23T16:00:00+00:00"),
            ("s3", "SOLUSDT", "M15", "LONG", "MOM", "TIME_EXIT_LOSS", -0.5, -0.55, -0.60, 0.8, 1.3, "2026-12-23T10:00:00+00:00", "2026-12-23T16:00:00+00:00"),
        ],
    )
    conn.commit()

    r1 = run_phase43_backlog_settlement_and_forensics(conn)
    assert r1["status"] == "RECONCILED_OK"
    assert r1["inserted"] == 3
    assert r1["by_outcome"] == {"LOSS": 1, "NOT_TRIGGERED": 1, "WIN": 1}

    r2 = run_phase43_backlog_settlement_and_forensics(conn)
    assert r2["inserted"] == 0
    assert r2["already_present"] == 3

    # Verify original direction preserved for expired LONG signal
    row = conn.execute("SELECT settlement_id, direction, economic_outcome FROM p43_settlement_ledger WHERE signal_id='s1'").fetchone()
    assert row[1] == "LONG"
    assert row[2] == "NOT_TRIGGERED"

    # Correction ledger preserves original record untouched
    c = record_settlement_correction(conn, row[0], "NOT_TRIGGERED", "DATA_UNAVAILABLE", "audit note", "ref-1")
    assert c["original_preserved"] is True
    assert conn.execute("SELECT economic_outcome FROM p43_settlement_ledger WHERE signal_id='s1'").fetchone()[0] == "NOT_TRIGGERED"
    assert conn.execute("SELECT COUNT(*) FROM p43_settlement_corrections").fetchone()[0] == 1
    conn.close()


def test_moti_summary_and_all_46_reports() -> None:
    msg = format_moti_phase43_summary({"total_inspected": 190, "by_outcome": {"WIN": 30, "LOSS": 35, "NOT_TRIGGERED": 120}})
    assert msg.startswith("Hi Vishesh!")
    assert "190" in msg
    assert "live trading remains disabled" in msg.lower()

    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_43_*.md"))
    assert len(reports) >= 46, f"Expected >= 46 Phase 43 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"
