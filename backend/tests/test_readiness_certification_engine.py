"""Unit tests for dynamic Level 0-5 Readiness Certification Engine."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.core.readiness_certification_engine import (
    SAFETY_LOCKS,
    VALID_STATUSES,
    compute_readiness_matrix,
)


def test_matrix_live_db_honest_level_and_safety_locks():
    res = compute_readiness_matrix()
    assert res["current_level"] <= 2
    assert res["manual_signal_status"] == "MANUAL_SIGNAL_NOT_READY"
    assert res["live_decision"] == "WAIT"
    assert res["safety_locks"] == SAFETY_LOCKS
    assert res["safety_locks"]["live_trading_enabled"] is False
    assert res["safety_locks"]["execution_allowed"] is False
    assert res["safety_locks"]["shadow_mode"] is True
    assert res["total_gates"] >= 18
    for g in res["gates"]:
        assert g["status"] in VALID_STATUSES


def test_matrix_empty_tmp_db_reports_level_0(tmp_path: Path):
    db = tmp_path / "empty.db"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE dummy (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()

    res = compute_readiness_matrix(db_path=db)
    assert res["current_level"] == 0
    assert res["readiness_label"] == "LEVEL 0 — NOT_READY"
    assert res["manual_signal_status"] == "MANUAL_SIGNAL_NOT_READY"
    statuses = {g["gate_id"]: g["status"] for g in res["gates"]}
    assert statuses["L0-01"] == "FAIL"
    assert statuses["L1-01"] == "FAIL"
    assert statuses["L2-01"] == "FAIL"
    assert statuses["L5-03"] == "FAIL"
