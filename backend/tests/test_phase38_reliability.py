"""Deterministic Phase 38 tests: readiness, frozen worker, backoff breaker, disk protection, backup, incidents."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.core.master_reliability_controller import (
    RELIABILITY_VERSION,
    SAFETY_LOCK,
    classify_disk_pressure,
    compute_backoff_seconds,
    create_and_verify_sqlite_backup,
    detect_frozen_worker,
    evaluate_system_readiness,
    format_moti_reliability_summary,
    record_incident,
)


def test_readiness_frozen_backoff_and_disk():
    assert evaluate_system_readiness(False, True, True, True)["state"] == "OFFLINE"
    assert evaluate_system_readiness(True, True, False, True)["state"] == "BLOCKED"
    assert evaluate_system_readiness(True, True, True, False)["state"] == "BLOCKED"
    assert evaluate_system_readiness(True, False, True, True)["state"] == "STALE"
    ok = evaluate_system_readiness(True, True, True, True)
    assert ok["state"] == "HEALTHY" and ok["safe_for_analysis"] is True

    assert detect_frozen_worker(150.0, 10.0)["reason"] == "HEARTBEAT_MISSING"
    assert detect_frozen_worker(10.0, 700.0)["reason"] == "PROGRESS_FROZEN"
    assert detect_frozen_worker(10.0, 20.0)["frozen"] is False

    b0 = compute_backoff_seconds(0, jitter_seed=1)
    b3 = compute_backoff_seconds(3, jitter_seed=1)
    assert b0["allowed"] is True and b3["delay_s"] > b0["delay_s"]
    b_max = compute_backoff_seconds(8, max_attempts=8)
    assert b_max["allowed"] is False and b_max["state"] == "MANUAL_INTERVENTION_REQUIRED"

    assert classify_disk_pressure(2.0)["allow_research"] is False
    assert classify_disk_pressure(4.5)["status"] == "CRITICAL_LOW_DISK"
    assert classify_disk_pressure(8.0)["status"] == "WARNING_LOW_DISK"
    assert classify_disk_pressure(25.0)["status"] == "HEALTHY"


def test_backup_restore_incidents_and_moti(tmp_path: Path):
    src = tmp_path / "src.db"
    c = sqlite3.connect(str(src))
    c.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, val TEXT)")
    c.execute("INSERT INTO t (val) VALUES ('ok')")
    c.commit()
    c.close()

    res = create_and_verify_sqlite_backup(src, tmp_path / "bak")
    assert res["verified"] is True
    assert res["quick_check"] == "ok"
    assert len(res["sha256"]) == 64

    inc_conn = sqlite3.connect(":memory:")
    inc = record_incident(inc_conn, "disk_monitor", "CRITICAL", "Free disk below 5 GB")
    assert inc["incident_id"].startswith("inc-")
    assert inc["status"] == "OPEN"
    inc_conn.close()

    msg = format_moti_reliability_summary({"disk_free_gb": 4.54, "sqlite_quick_check": "ok", "disk_status": "CRITICAL_LOW_DISK"})
    assert msg.startswith("Hi Vishesh!")
    assert "disabled" in msg.lower()
    assert RELIABILITY_VERSION.startswith("cf-reliability-v38")
    assert SAFETY_LOCK["live_trading_enabled"] is False
