"""Phase 41: Critical Blocker Resolution & Infrastructure Recovery tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.core.phase41_recovery import (
    PHASE40_BLOCKERS,
    SAFETY_LOCK,
    classify_expired_settlement,
    ensure_phase41_schema,
    format_moti_phase41_summary,
    reconcile_expired_settlement_backlog,
    sync_blocker_registry,
)


def _make_memory_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE cf_expired_signal_settlements (
            signal_id TEXT PRIMARY KEY,
            settlement_status TEXT NOT NULL,
            net_r_1x REAL,
            exit_timestamp_utc TEXT,
            settled_at_utc TEXT NOT NULL
        )
        """
    )
    conn.executemany(
        "INSERT INTO cf_expired_signal_settlements VALUES (?, ?, ?, ?, ?)",
        [
            ("sig-missed-sl", "MISSED_SL_LOSS", -1.01, "2026-12-23T08:00:00+00:00", "2026-12-23T16:00:00+00:00"),
            ("sig-missed-tp2", "MISSED_TP2_WIN", 2.10, "2026-12-23T08:30:00+00:00", "2026-12-23T16:00:00+00:00"),
            ("sig-time-loss-nosnap", "TIME_EXIT_LOSS", -0.45, "2026-12-23T09:00:00+00:00", "2026-12-23T16:00:00+00:00"),
            ("sig-time-win-snap", "TIME_EXIT_PROFIT", 0.85, "2026-12-23T09:30:00+00:00", "2026-12-23T16:00:00+00:00"),
            ("sig-unknown", "WEIRD_STATUS", 0.0, None, "2026-12-23T16:00:00+00:00"),
        ],
    )
    conn.commit()
    return conn


def test_phase41_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_classify_expired_settlement_honesty() -> None:
    st, _ = classify_expired_settlement("MISSED_SL_LOSS", -1.0, has_causal_snapshot=True)
    assert st == "RESEARCH_ONLY"

    st, _ = classify_expired_settlement("MISSED_TP2_WIN", 2.1, has_causal_snapshot=False)
    assert st == "RESEARCH_ONLY"

    st, _ = classify_expired_settlement("TIME_EXIT_LOSS", -0.4, has_causal_snapshot=False)
    assert st == "DATA_INSUFFICIENT"

    st, _ = classify_expired_settlement("TIME_EXIT_PROFIT", 0.9, has_causal_snapshot=True)
    assert st == "LEARNING_ELIGIBLE"

    st, _ = classify_expired_settlement("TIME_EXIT_PROFIT", None, has_causal_snapshot=True)
    assert st == "DATA_INSUFFICIENT"

    st, _ = classify_expired_settlement("OTHER", 0.1, has_causal_snapshot=True)
    assert st == "QUARANTINED"


def test_reconcile_expired_settlement_backlog_idempotent_non_destructive() -> None:
    conn = _make_memory_db()
    ensure_phase41_schema(conn)
    # Record a causal snapshot ONLY for sig-time-win-snap
    conn.execute(
        """
        INSERT INTO p35_immutable_predictions (
            prediction_id, campaign_id, symbol, timeframe, direction,
            strategy_id, strategy_version, model_version, feature_hash,
            predicted_at_ms, outcome_available_ms, config_hash, payload_json, created_at_utc
        ) VALUES ('sig-time-win-snap', 'c1', 'BTCUSDT', 'M15', 'LONG', 'CF_MOM', 'v1', 'm1', 'fh', 1000, NULL, 'ch', '{}', '2026-12-23T05:00:00+00:00')
        """
    )
    conn.commit()

    r1 = reconcile_expired_settlement_backlog(conn)
    assert r1["status"] == "RECONCILED_OK"
    assert r1["total_settlements"] == 5
    assert r1["inserted"] == 5
    assert r1["unreconciled_remaining"] == 0
    assert r1["historical_rows_deleted"] == 0
    assert r1["fabricated_features_created"] == 0
    assert r1["by_classification"] == {
        "DATA_INSUFFICIENT": 1,
        "LEARNING_ELIGIBLE": 1,
        "QUARANTINED": 1,
        "RESEARCH_ONLY": 2,
    }

    # Re-run must be strictly idempotent
    r2 = reconcile_expired_settlement_backlog(conn)
    assert r2["inserted"] == 0
    assert r2["already_present"] == 5
    assert r2["unreconciled_remaining"] == 0

    # Original table completely intact
    assert conn.execute("SELECT COUNT(*) FROM cf_expired_signal_settlements").fetchone()[0] == 5
    conn.close()


def test_sync_blocker_registry_tracks_all_14_blockers() -> None:
    conn = _make_memory_db()
    res = sync_blocker_registry(
        conn,
        status_overrides={
            "LEARNING_BACKLOG_189_EXPIRED_SETTLEMENTS": {
                "status": "RESOLVED_VERIFIED",
                "resolution_note": "Verified idempotent reconciliation.",
            }
        },
    )
    assert len(PHASE40_BLOCKERS) == 14
    assert res["total_blockers"] == 14
    assert res["by_status"]["RESOLVED_VERIFIED"] == 1
    row = conn.execute(
        "SELECT status, resolution_note FROM p41_blocker_registry WHERE blocker_id='LEARNING_BACKLOG_189_EXPIRED_SETTLEMENTS'"
    ).fetchone()
    assert row == ("RESOLVED_VERIFIED", "Verified idempotent reconciliation.")
    conn.close()


def test_moti_summary_grounded_and_safe() -> None:
    summary = format_moti_phase41_summary({
        "reconciliation": {"total_settlements": 190, "unreconciled_remaining": 0},
        "disk_free_gb": 4.54,
        "blocker_summary": {"total_blockers": 14, "by_status": {"RESOLVED_VERIFIED": 1}},
    })
    assert summary.startswith("Hi Vishesh!")
    assert "190" in summary
    assert "4.54 GB" in summary
    assert "Live trading remains disabled" in summary


def test_phase41_reports_exist_and_non_empty() -> None:
    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    expected = [
        "PHASE_41_BLOCKER_REGISTRY.md",
        "PHASE_41_SOURCE_AUDIT.md",
        "PHASE_41_MISSING_IMPLEMENTATIONS.md",
        "PHASE_41_DISK_RECOVERY.md",
        "PHASE_41_DATABASE_INTEGRITY.md",
        "PHASE_41_PERFORMANCE_BASELINE.md",
        "PHASE_41_LEARNING_BACKLOG.md",
        "PHASE_41_SCANNER_AUDIT.md",
        "PHASE_41_DATASET_INVENTORY.md",
        "PHASE_41_LIBRARY_INVENTORY.md",
        "PHASE_41_STRATEGY_FAILURES.md",
        "PHASE_41_SECURITY_AUDIT.md",
        "PHASE_41_RESEARCH_PLAN.md",
        "PHASE_41_REGRESSION_TESTS.md",
        "PHASE_41_LIVE_VERIFICATION.md",
        "PHASE_41_FINAL_ACCEPTANCE_REPORT.md",
    ]
    for name in expected:
        fp = docs_dir / name
        assert fp.exists(), f"Missing {name}"
        assert fp.stat().st_size > 100, f"Report too small: {name}"
