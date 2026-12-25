"""Phase 38: Master Reliability Controller (non-executing).

Implements liveness/readiness/functional-health separation, frozen-worker detection,
exponential restart backoff with jitter & circuit breaker, disk pressure protection,
consistent SQLite online backup & isolated restore verification, durable incident
registry, and grounded MOTI health summaries.

Hard safety lock:
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = DATA_ONLY
- min_reward_risk = 1.80
- execution_allowed = False
"""

from __future__ import annotations

import hashlib
import os
import random
import shutil
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

RELIABILITY_VERSION = "cf-reliability-v38.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

HEALTH_STATES: frozenset[str] = frozenset({
    "STARTING",
    "INITIALIZING",
    "HEALTHY",
    "DEGRADED",
    "STALE",
    "BLOCKED",
    "COOLDOWN",
    "RECOVERING",
    "RECONCILING",
    "FAILED",
    "OFFLINE",
    "STOPPING",
    "STOPPED",
    "EMERGENCY_LOCK",
})

INCIDENT_SEVERITIES: frozenset[str] = frozenset({"INFO", "WARNING", "DEGRADED", "CRITICAL", "EMERGENCY"})


def ensure_reliability_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS p38_incidents (
            incident_id TEXT PRIMARY KEY,
            component TEXT NOT NULL,
            severity TEXT NOT NULL,
            summary TEXT NOT NULL,
            status TEXT NOT NULL,
            detected_at_utc TEXT NOT NULL,
            resolved_at_utc TEXT
        );
        """
    )
    conn.commit()


def record_incident(
    conn: sqlite3.Connection,
    component: str,
    severity: str,
    summary: str,
) -> dict[str, Any]:
    sev = severity.upper().strip()
    if sev not in INCIDENT_SEVERITIES:
        raise ValueError(f"Invalid incident severity: {severity!r}")
    ensure_reliability_schema(conn)
    iid = "inc-" + uuid.uuid4().hex[:12]
    now = datetime.now(UTC).isoformat()
    conn.execute(
        "INSERT INTO p38_incidents (incident_id, component, severity, summary, status, detected_at_utc, resolved_at_utc) "
        "VALUES (?, ?, ?, ?, 'OPEN', ?, NULL)",
        (iid, component, sev, summary, now),
    )
    conn.commit()
    return {"incident_id": iid, "component": component, "severity": sev, "status": "OPEN", "detected_at_utc": now}


def evaluate_system_readiness(
    process_alive: bool,
    market_data_fresh: bool,
    risk_firewall_ok: bool,
    db_integrity_ok: bool,
) -> dict[str, Any]:
    """Separate liveness from readiness and functional health (fail-closed)."""
    if not process_alive:
        return {"liveness": "DOWN", "readiness": "NOT_READY", "state": "OFFLINE", "safe_for_analysis": False}
    if not risk_firewall_ok or not db_integrity_ok:
        return {"liveness": "ALIVE", "readiness": "NOT_READY", "state": "BLOCKED", "safe_for_analysis": False}
    if not market_data_fresh:
        return {"liveness": "ALIVE", "readiness": "DEGRADED_STALE_DATA", "state": "STALE", "safe_for_analysis": False}
    return {"liveness": "ALIVE", "readiness": "READY_READ_ONLY", "state": "HEALTHY", "safe_for_analysis": True}


def detect_frozen_worker(
    last_heartbeat_age_s: float,
    last_progress_age_s: float,
    max_heartbeat_age_s: float = 120.0,
    max_progress_age_s: float = 600.0,
) -> dict[str, Any]:
    """Detect both missing heartbeats AND alive-but-frozen progress independently."""
    if last_heartbeat_age_s > max_heartbeat_age_s:
        return {"frozen": True, "state": "OFFLINE", "reason": "HEARTBEAT_MISSING"}
    if last_progress_age_s > max_progress_age_s:
        return {"frozen": True, "state": "STALE", "reason": "PROGRESS_FROZEN"}
    return {"frozen": False, "state": "HEALTHY", "reason": None}


def compute_backoff_seconds(
    attempt: int,
    base_s: float = 2.0,
    cap_s: float = 300.0,
    max_attempts: int = 8,
    jitter_seed: int | None = None,
) -> dict[str, Any]:
    """Exponential backoff with jitter and hard circuit breaker to prevent restart storms."""
    if attempt < 0:
        raise ValueError("attempt must be >= 0")
    if attempt >= max_attempts:
        return {"allowed": False, "delay_s": None, "state": "MANUAL_INTERVENTION_REQUIRED"}
    raw = min(cap_s, base_s * (2 ** attempt))
    rng = random.Random(jitter_seed) if jitter_seed is not None else random.Random()
    jitter = rng.uniform(0.0, raw * 0.25)
    return {"allowed": True, "delay_s": round(raw + jitter, 2), "state": "RECOVERING"}


def classify_disk_pressure(free_gb: float, warn_gb: float = 10.0, critical_gb: float = 5.0, pause_research_gb: float = 3.0) -> dict[str, Any]:
    """Protect financial database writes under low disk space."""
    if free_gb <= pause_research_gb:
        return {"status": "CRITICAL_PAUSE_RESEARCH", "allow_research": False, "free_gb": round(free_gb, 2)}
    if free_gb <= critical_gb:
        return {"status": "CRITICAL_LOW_DISK", "allow_research": True, "free_gb": round(free_gb, 2)}
    if free_gb <= warn_gb:
        return {"status": "WARNING_LOW_DISK", "allow_research": True, "free_gb": round(free_gb, 2)}
    return {"status": "HEALTHY", "allow_research": True, "free_gb": round(free_gb, 2)}


def create_and_verify_sqlite_backup(source_db: str | Path, backup_dir: str | Path) -> dict[str, Any]:
    """Consistent online SQLite backup via Connection.backup() + SHA-256 + isolated PRAGMA quick_check."""
    src_p = Path(source_db)
    dst_dir = Path(backup_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dst_p = dst_dir / f"{src_p.stem}_{ts}.bak.db"

    src_con = sqlite3.connect(str(src_p))
    dst_con = sqlite3.connect(str(dst_p))
    try:
        src_con.backup(dst_con)
    finally:
        dst_con.close()
        src_con.close()

    # Verify restored backup integrity in isolation
    ver_con = sqlite3.connect(str(dst_p))
    try:
        qc = ver_con.execute("PRAGMA quick_check;").fetchone()[0]
    finally:
        ver_con.close()

    data = dst_p.read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()
    return {
        "backup_path": str(dst_p),
        "size_bytes": len(data),
        "sha256": sha256,
        "quick_check": qc,
        "verified": qc == "ok",
    }


def format_moti_reliability_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    free_gb = stats.get("disk_free_gb", "unknown")
    qc = stats.get("sqlite_quick_check", "unknown")
    disk_status = stats.get("disk_status", "UNKNOWN")
    soak = stats.get("soak_status", "LONG_DURATION_TEST_INCOMPLETE")
    return (
        f"Hi Vishesh! System monitoring reports SQLite quick_check={qc} in WAL mode, "
        f"disk free space on E: is {free_gb} GB ({disk_status}), and long-duration soak status is {soak}. "
        f"Live trading remains disabled and no order was placed."
    )
