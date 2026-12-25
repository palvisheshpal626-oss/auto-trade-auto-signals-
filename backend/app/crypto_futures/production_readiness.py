"""Phase 20 Final Real Account Readiness, Production Certification & Interlock Engine.

Version: cf-production-readiness-v20.0.0

Implements:
- Persistent SQLite readiness gate registry (`cf_readiness_gates`, `cf_readiness_certificates`)
- Fail-closed 25-gate (`G01`–`G25`) evaluation (percentage score NEVER overrides a mandatory failure)
- Evidence expiration detection (`EXPIRED`)
- Fail-closed LIVE activation interlock & continuous pre-order interlock
- Internal readiness certificate generator (technical record, NOT regulatory approval or profit guarantee)
- Grounded MOTI final readiness summary ("Hi Vishesh!")

Non-negotiable safety lock:
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- min_reward_risk = 1.80
- final_verdict = "NOT_READY_FOR_LIVE"
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

READINESS_VERSION = "cf-production-readiness-v20.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "min_reward_risk": 1.80,
    "adapter_capability": "DATA_ONLY",
}

GATE_STATUSES = frozenset(
    {"PASS", "FAIL", "PARTIAL", "PENDING", "BLOCKED", "EXPIRED", "NOT_APPLICABLE"}
)

FINAL_VERDICTS = frozenset(
    {
        "NOT_READY_FOR_LIVE",
        "TECHNICALLY_READY_PERFORMANCE_PENDING",
        "PERFORMANCE_VALIDATED_EXECUTION_PENDING",
        "SECURITY_REVIEW_PENDING",
        "LEGAL_ELIGIBILITY_UNVERIFIED",
        "INDEPENDENT_REVIEW_PENDING",
        "ELIGIBLE_FOR_OPERATOR_REVIEW",
        "READY_FOR_RESTRICTED_PILOT",
        "PILOT_AUTHORIZATION_REQUIRED",
        "LIVE_AUTHORIZATION_DISABLED",
    }
)

READINESS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_readiness_gates (
    gate_id TEXT PRIMARY KEY,
    gate_name TEXT NOT NULL,
    gate_category TEXT NOT NULL,
    mandatory INTEGER NOT NULL,
    provider TEXT NOT NULL,
    environment TEXT NOT NULL,
    verification_status TEXT NOT NULL,
    verification_timestamp TEXT NOT NULL,
    evidence_reference TEXT NOT NULL,
    source_commit TEXT NOT NULL,
    configuration_hash TEXT NOT NULL,
    failure_reason TEXT,
    remaining_requirements TEXT,
    reviewer_status TEXT NOT NULL,
    expiration_timestamp TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cf_readiness_certificates (
    certificate_id TEXT PRIMARY KEY,
    generated_at_utc TEXT NOT NULL,
    source_commit TEXT NOT NULL,
    configuration_hash TEXT NOT NULL,
    passed_count INTEGER NOT NULL,
    failed_count INTEGER NOT NULL,
    pending_count INTEGER NOT NULL,
    blocked_count INTEGER NOT NULL,
    partial_count INTEGER NOT NULL,
    expired_count INTEGER NOT NULL,
    completion_pct REAL NOT NULL,
    final_verdict TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
"""


def ensure_readiness_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(READINESS_SCHEMA_SQL)
    conn.commit()


def is_gate_expired(expiration_timestamp_utc: str, *, now_utc: str | None = None) -> bool:
    now_dt = datetime.fromisoformat((now_utc or datetime.now(UTC).isoformat()).replace("Z", "+00:00"))
    exp_dt = datetime.fromisoformat(expiration_timestamp_utc.replace("Z", "+00:00"))
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=UTC)
    if exp_dt.tzinfo is None:
        exp_dt = exp_dt.replace(tzinfo=UTC)
    return now_dt >= exp_dt


def evaluate_live_activation_interlock(
    gates: list[dict[str, Any]],
    *,
    live_trading_enabled: bool = False,
    real_trading_authorized: bool = False,
    kill_switch_active: bool = False,
    account_mismatch: bool = False,
    unknown_orders_count: int = 0,
    now_utc: str | None = None,
) -> dict[str, Any]:
    """Fail-closed interlock: completion percentage NEVER overrides a mandatory failure."""
    counts = {s: 0 for s in ("PASS", "FAIL", "PARTIAL", "PENDING", "BLOCKED", "EXPIRED", "NOT_APPLICABLE")}
    blocking_gates: list[str] = []

    for g in gates:
        status = str(g.get("verification_status", "PENDING")).upper()
        if status not in GATE_STATUSES:
            status = "PENDING"
        exp = g.get("expiration_timestamp")
        if status == "PASS" and exp and is_gate_expired(str(exp), now_utc=now_utc):
            status = "EXPIRED"
        counts[status] += 1
        mandatory = bool(g.get("mandatory", True))
        if mandatory and status in ("FAIL", "PARTIAL", "PENDING", "BLOCKED", "EXPIRED"):
            blocking_gates.append(f"{g.get('gate_id')}:{status}")

    total_applicable = max(1, len(gates) - counts["NOT_APPLICABLE"])
    completion_pct = round((counts["PASS"] / total_applicable) * 100.0, 2)

    hard_blocks: list[str] = []
    if not live_trading_enabled:
        hard_blocks.append("LIVE_TRADING_DISABLED")
    if not real_trading_authorized:
        hard_blocks.append("REAL_TRADING_NOT_AUTHORIZED")
    if kill_switch_active:
        hard_blocks.append("KILL_SWITCH_ACTIVE")
    if account_mismatch:
        hard_blocks.append("ACCOUNT_MISMATCH")
    if unknown_orders_count > 0:
        hard_blocks.append(f"UNKNOWN_ORDERS_{unknown_orders_count}")

    live_allowed = (len(blocking_gates) == 0 and len(hard_blocks) == 0)
    final_verdict = "READY_FOR_RESTRICTED_PILOT" if live_allowed else "NOT_READY_FOR_LIVE"

    return {
        "live_allowed": live_allowed,
        "final_verdict": final_verdict,
        "completion_pct": completion_pct,
        "total_gates": len(gates),
        "counts": counts,
        "blocking_mandatory_gates": blocking_gates,
        "hard_blocks": hard_blocks,
    }


def check_preorder_interlock(
    *,
    readiness_verdict: str,
    account_matched: bool,
    environment: str,
    data_fresh: bool,
    calibrated: bool,
    expected_net_r: float | None,
    reward_to_risk: float | None,
    m18_approved: bool,
    kill_switch_active: bool,
    min_reward_risk: float = 1.80,
) -> dict[str, Any]:
    """Continuous pre-order interlock; prior certificates never bypass live checks."""
    reasons: list[str] = []
    if "LIVE" in environment.upper() and readiness_verdict != "READY_FOR_RESTRICTED_PILOT":
        reasons.append("NOT_READY_FOR_LIVE")
    if not account_matched:
        reasons.append("ACCOUNT_MISMATCH")
    if not data_fresh:
        reasons.append("STALE_MARKET_DATA")
    if not calibrated:
        reasons.append("CALIBRATION_UNAVAILABLE")
    if expected_net_r is None or expected_net_r <= 0.0:
        reasons.append("NON_POSITIVE_EXPECTED_NET_R")
    if reward_to_risk is None or reward_to_risk < min_reward_risk:
        reasons.append(f"RR_BELOW_MIN_{min_reward_risk:.2f}")
    if not m18_approved:
        reasons.append("M18_RISK_REJECTED")
    if kill_switch_active:
        reasons.append("KILL_SWITCH_ACTIVE")
    return {"allowed": len(reasons) == 0, "reasons": reasons}


def persist_readiness_snapshot(
    conn: sqlite3.Connection,
    *,
    gates: list[dict[str, Any]],
    source_commit: str,
    configuration_hash: str,
    validity_days: int = 7,
) -> dict[str, Any]:
    ensure_readiness_schema(conn)
    now_dt = datetime.now(UTC)
    now_utc = now_dt.isoformat()
    exp_utc = (now_dt + timedelta(days=validity_days)).isoformat()

    normalized: list[dict[str, Any]] = []
    for g in gates:
        exp = g.get("expiration_timestamp") or exp_utc
        row = {
            "gate_id": g["gate_id"],
            "gate_name": g["gate_name"],
            "gate_category": g["gate_category"],
            "mandatory": int(bool(g.get("mandatory", True))),
            "provider": g.get("provider", "ALL"),
            "environment": g.get("environment", "SHADOW_DATA_ONLY"),
            "verification_status": g["verification_status"],
            "verification_timestamp": now_utc,
            "evidence_reference": g["evidence_reference"],
            "source_commit": source_commit,
            "configuration_hash": configuration_hash,
            "failure_reason": g.get("failure_reason"),
            "remaining_requirements": g.get("remaining_requirements"),
            "reviewer_status": g.get("reviewer_status", "AUTOMATED_EVIDENCE_ONLY"),
            "expiration_timestamp": exp,
        }
        normalized.append(row)
        conn.execute(
            """
            INSERT INTO cf_readiness_gates (
                gate_id, gate_name, gate_category, mandatory, provider, environment,
                verification_status, verification_timestamp, evidence_reference, source_commit,
                configuration_hash, failure_reason, remaining_requirements, reviewer_status,
                expiration_timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(gate_id) DO UPDATE SET
                verification_status=excluded.verification_status,
                verification_timestamp=excluded.verification_timestamp,
                evidence_reference=excluded.evidence_reference,
                source_commit=excluded.source_commit,
                configuration_hash=excluded.configuration_hash,
                failure_reason=excluded.failure_reason,
                remaining_requirements=excluded.remaining_requirements,
                reviewer_status=excluded.reviewer_status,
                expiration_timestamp=excluded.expiration_timestamp
            """,
            (
                row["gate_id"], row["gate_name"], row["gate_category"], row["mandatory"],
                row["provider"], row["environment"], row["verification_status"],
                row["verification_timestamp"], row["evidence_reference"], row["source_commit"],
                row["configuration_hash"], row["failure_reason"], row["remaining_requirements"],
                row["reviewer_status"], row["expiration_timestamp"],
            ),
        )

    interlock = evaluate_live_activation_interlock(
        normalized,
        live_trading_enabled=False,
        real_trading_authorized=False,
    )
    cert_id = f"cert-p20-{uuid.uuid4().hex[:10]}"
    payload = {
        "certificate_id": cert_id,
        "version": READINESS_VERSION,
        "generated_at_utc": now_utc,
        "source_commit": source_commit,
        "configuration_hash": configuration_hash,
        "safety_lock": SAFETY_LOCK,
        "interlock": interlock,
        "note": "Internal technical readiness record, not regulatory certification or profit guarantee.",
    }
    c = interlock["counts"]
    conn.execute(
        """
        INSERT INTO cf_readiness_certificates (
            certificate_id, generated_at_utc, source_commit, configuration_hash,
            passed_count, failed_count, pending_count, blocked_count, partial_count,
            expired_count, completion_pct, final_verdict, payload_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            cert_id, now_utc, source_commit, configuration_hash,
            c["PASS"], c["FAIL"], c["PENDING"], c["BLOCKED"], c["PARTIAL"],
            c["EXPIRED"], interlock["completion_pct"], interlock["final_verdict"],
            json.dumps(payload, sort_keys=True),
        ),
    )
    conn.commit()
    return payload


def build_moti_final_readiness_summary(interlock: dict[str, Any]) -> str:
    c = interlock["counts"]
    return (
        f"Hi Vishesh! Real-account status is {interlock['final_verdict']}. "
        f"Out of {interlock['total_gates']} gates, {c['PASS']} passed, {c['FAIL']} failed, "
        f"{c['PARTIAL']} are partial, {c['PENDING']} are pending, and {c['BLOCKED']} are blocked "
        f"({interlock['completion_pct']}% informational score). "
        f"Real trading remains disabled until all mandatory economic, execution, security, and legal gates pass."
    )
