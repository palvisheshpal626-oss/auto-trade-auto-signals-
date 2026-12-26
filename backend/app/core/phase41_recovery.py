"""Phase 41: Critical Blocker Resolution & Infrastructure Recovery (non-executing).

Implements:
- Durable `p41_blocker_registry` SQLite table tracking all 14 Phase 40 blockers.
- Non-destructive, idempotent `reconcile_expired_settlement_backlog` classifying every
  `cf_expired_signal_settlements` row into `p35_learning_events` without deleting any
  historical loss or fabricating missing causal feature snapshots.
- Grounded MOTI summary formatter.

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

import math
import sqlite3
from datetime import UTC, datetime
from typing import Any

from app.core.prospective_learning_engine import (
    ensure_learning_schema,
    make_learning_event_id,
)

PHASE41_VERSION = "cf-blocker-recovery-v41.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

PHASE40_BLOCKERS: tuple[dict[str, str], ...] = (
    {
        "blocker_id": "ZERO_VALIDATED_COST_ROBUST_STRATEGIES",
        "category": "ECONOMIC_EDGE",
        "severity": "CRITICAL",
        "responsible_party": "AI_RESEARCH_PHASES_42_55",
        "root_cause": "0/8 frozen strategies passed Phase 34 cost-aware walk-forward, DSR, and 5,000-path Monte Carlo gates.",
        "evidence_ref": "docs/PHASE_34_INDEPENDENT_VALIDATION.md",
        "repair_action": "Execute Phase 42-55 genuine feature, regime, labeling, and strategy edge research with purged walk-forward validation.",
        "status": "OPEN_RESEARCH_REQUIRED",
    },
    {
        "blocker_id": "CALIBRATED_PROBABILITY_UNAVAILABLE",
        "category": "CALIBRATION",
        "severity": "CRITICAL",
        "responsible_party": "AI_RESEARCH_PHASES_45_52",
        "root_cause": "Online River models showed negative BSS and AUC < 0.50 on delayed feedback; batch logreg SHORT BSS was only +0.00186.",
        "evidence_ref": "docs/PHASE_35_PROSPECTIVE_LEARNING.md",
        "repair_action": "Rebuild out-of-fold Platt/isotonic/conformal calibration pipeline and block uncalibrated probabilities from user advice.",
        "status": "OPEN_RESEARCH_REQUIRED",
    },
    {
        "blocker_id": "PERFORMANCE_TARGET_NOT_REACHED",
        "category": "ECONOMIC_EDGE",
        "severity": "CRITICAL",
        "responsible_party": "AI_RESEARCH_PHASES_42_59",
        "root_cause": "60-70% economic win rate research target (and 80% stretch goal) is not achieved net of realistic fees/slippage.",
        "evidence_ref": "docs/FINAL_SYSTEM_ACCEPTANCE.json",
        "repair_action": "Improve signal selectivity, net expected return, and cost-aware exits without lowering validation standards.",
        "status": "OPEN_RESEARCH_REQUIRED",
    },
    {
        "blocker_id": "LEARNING_BACKLOG_189_EXPIRED_SETTLEMENTS",
        "category": "INFRASTRUCTURE_LEARNING",
        "severity": "HIGH",
        "responsible_party": "PHASE_41_RECOVERY",
        "root_cause": "190 cf_expired_signal_settlements existed against only 1 cf_learning_events row, with no honest classification separating MISSED_* research rows from TIME_EXIT_* rows lacking causal feature snapshots.",
        "evidence_ref": "docs/PHASE_41_LEARNING_BACKLOG.md",
        "repair_action": "Run idempotent reconcile_expired_settlement_backlog into p35_learning_events with zero loss deletion and zero fabricated features.",
        "status": "REPAIR_IN_PROGRESS",
    },
    {
        "blocker_id": "CRITICAL_LOW_DISK_E_DRIVE_4.54_GB",
        "category": "INFRASTRUCTURE_STORAGE",
        "severity": "CRITICAL",
        "responsible_party": "OPERATOR_APPROVAL_REQUIRED",
        "root_cause": "E: drive has only 4.54 GB free out of 97.65 GB (~4.6% free).",
        "evidence_ref": "docs/PHASE_41_DISK_RECOVERY.md",
        "repair_action": "Present exact directory breakdown and non-destructive cleanup proposal (build caches only); execute only after operator approval.",
        "status": "OPERATOR_APPROVAL_REQUIRED",
    },
    {
        "blocker_id": "GITHUB_REPO_PUBLIC_VISIBILITY",
        "category": "SECURITY_GOVERNANCE",
        "severity": "CRITICAL",
        "responsible_party": "OPERATOR",
        "root_cause": "GitHub remote repository visibility was verified as PUBLIC.",
        "evidence_ref": "docs/PHASE_41_SECURITY_AUDIT.md",
        "repair_action": "Operator must switch repository visibility to Private before pushing new commits; read-only secret scan run in Phase 41.",
        "status": "OPERATOR_ACTION_REQUIRED",
    },
    {
        "blocker_id": "DEMO_AUTHORIZATION_REQUIRED",
        "category": "GOVERNANCE",
        "severity": "HIGH",
        "responsible_party": "OPERATOR",
        "root_cause": "No explicit written operator authorization for autonomous DEMO order placement.",
        "evidence_ref": "docs/PHASE_39_DEMO_CAMPAIGN.md",
        "repair_action": "Keep shadow_mode=true and live_trading_enabled=false until written authorization is recorded.",
        "status": "OPERATOR_ACTION_REQUIRED",
    },
    {
        "blocker_id": "DEMO_CREDENTIALS_REQUIRED",
        "category": "INTEGRATION",
        "severity": "HIGH",
        "responsible_party": "OPERATOR",
        "root_cause": "No Binance Futures Testnet API credentials configured; adapter remains DATA_ONLY.",
        "evidence_ref": "docs/PHASE_39_DEMO_CAMPAIGN.md",
        "repair_action": "Operator provides testnet-only credentials if DEMO execution testing is authorized later.",
        "status": "BLOCKED_EXTERNAL",
    },
    {
        "blocker_id": "BINANCE_AUTHENTICATED_HISTORY_REQUIRED",
        "category": "INTEGRATION",
        "severity": "MEDIUM",
        "responsible_party": "OPERATOR",
        "root_cause": "Read-only authenticated Binance trade/order history sync is not configured.",
        "evidence_ref": "docs/PHASE_36_TRADING_JOURNAL.md",
        "repair_action": "Support manual journal import without real-account credentials; connect read-only key only if operator chooses.",
        "status": "BLOCKED_EXTERNAL",
    },
    {
        "blocker_id": "OPERATOR_VERIFICATION_REQUIRED_PHYSICAL_VOICE",
        "category": "VERIFICATION",
        "severity": "MEDIUM",
        "responsible_party": "OPERATOR",
        "root_cause": "Physical microphone, wake word, and speaker output for MOTI cannot be verified headlessly.",
        "evidence_ref": "docs/PHASE_37_MOTI_ASSISTANT.md",
        "repair_action": "Operator performs physical voice check using MOTI checklist.",
        "status": "OPERATOR_ACTION_REQUIRED",
    },
    {
        "blocker_id": "INDEPENDENT_REVIEW_PENDING",
        "category": "GOVERNANCE",
        "severity": "HIGH",
        "responsible_party": "INDEPENDENT_REVIEWER",
        "root_cause": "No independent third-party review has signed off on methodology, stats, or safety controls.",
        "evidence_ref": "docs/FINAL_SYSTEM_ACCEPTANCE.json",
        "repair_action": "Submit Phase 40/41+ evidence package to independent reviewer after economic edge is achieved.",
        "status": "PENDING_EXTERNAL",
    },
    {
        "blocker_id": "LONG_DURATION_TEST_INCOMPLETE",
        "category": "RELIABILITY",
        "severity": "MEDIUM",
        "responsible_party": "INFRASTRUCTURE_OPS",
        "root_cause": "Continuous 24/7 multi-day soak test has not been completed; scanner freshness is 160/461 (34.7%) within 6h.",
        "evidence_ref": "docs/PHASE_41_SCANNER_AUDIT.md",
        "repair_action": "Resolve scanner freshness bottleneck and execute monitored multi-day soak test.",
        "status": "OPEN_INFRASTRUCTURE",
    },
    {
        "blocker_id": "ELECTRON_VERIFICATION_PENDING",
        "category": "VERIFICATION",
        "severity": "LOW",
        "responsible_party": "OPERATOR",
        "root_cause": "Packaged desktop Electron binary requires interactive GUI launch verification.",
        "evidence_ref": "docs/PHASE_41_LIVE_VERIFICATION.md",
        "repair_action": "Operator launches desktop executable and confirms dashboard + MOTI panel rendering.",
        "status": "OPERATOR_ACTION_REQUIRED",
    },
    {
        "blocker_id": "LEGAL_REGULATORY_REVIEW_INDIA_PENDING",
        "category": "COMPLIANCE",
        "severity": "HIGH",
        "responsible_party": "OPERATOR_LEGAL",
        "root_cause": "Applicable Indian tax, FEMA, and crypto-derivatives regulatory compliance review is outside software scope.",
        "evidence_ref": "docs/OPERATOR_HANDOVER_GUIDE.md",
        "repair_action": "Operator consults qualified legal/tax advisor before any manual real-account trading.",
        "status": "PENDING_EXTERNAL",
    },
)


def ensure_phase41_schema(conn: sqlite3.Connection) -> None:
    """Create Phase 41 durable blocker registry and ensure Phase 35 learning tables exist."""
    ensure_learning_schema(conn)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS p41_blocker_registry (
            blocker_id TEXT PRIMARY KEY,
            category TEXT NOT NULL,
            severity TEXT NOT NULL,
            responsible_party TEXT NOT NULL,
            root_cause TEXT NOT NULL,
            evidence_ref TEXT NOT NULL,
            repair_action TEXT NOT NULL,
            status TEXT NOT NULL,
            resolution_note TEXT,
            updated_at_utc TEXT NOT NULL
        )
        """
    )
    conn.commit()


def _parse_iso_ms(ts: str | None) -> int:
    if not ts:
        return 0
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return int(dt.timestamp() * 1000)
    except ValueError:
        return 0


def classify_expired_settlement(
    settlement_status: str | None,
    net_r_1x: Any,
    has_causal_snapshot: bool,
) -> tuple[str, str]:
    """Classify an expired settlement honestly without fabricating features or outcomes.

    Returns (learning_event_status, reason_code).
    """
    st = (settlement_status or "").strip().upper()
    if st.startswith("MISSED_"):
        return ("RESEARCH_ONLY", "UNTRIGGERED_OR_EXPIRED_MISSED_FILL_NOT_REALIZED_TRADE")
    if st.startswith("TIME_EXIT_"):
        try:
            r_val = float(net_r_1x)
            r_valid = math.isfinite(r_val)
        except (TypeError, ValueError):
            r_valid = False
        if has_causal_snapshot and r_valid:
            return ("LEARNING_ELIGIBLE", "CAUSAL_SNAPSHOT_PRESENT_TIME_EXIT")
        if not r_valid:
            return ("DATA_INSUFFICIENT", "MISSING_OR_NONFINITE_NET_R_1X")
        return ("DATA_INSUFFICIENT", "MISSING_ORIGINAL_CAUSAL_FEATURE_SNAPSHOT")
    return ("QUARANTINED", f"UNKNOWN_SETTLEMENT_STATUS:{st or 'EMPTY'}")


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def reconcile_expired_settlement_backlog(
    conn: sqlite3.Connection,
    consumer_id: str = "p41_backlog_reconciler",
    model_version: str = "v41_audit_only",
    feature_version: str = "none_missing_snapshot",
) -> dict[str, Any]:
    """Idempotently classify every cf_expired_signal_settlements row into p35_learning_events.

    Safety guarantees:
    - Never deletes or modifies any row in cf_expired_signal_settlements.
    - Never deletes historical losses.
    - Never fabricates missing causal feature vectors.
    - Re-running the reconciler is strictly idempotent (zero duplicate rows).
    """
    ensure_phase41_schema(conn)
    if not _table_exists(conn, "cf_expired_signal_settlements"):
        return {
            "status": "TABLE_MISSING",
            "total_settlements": 0,
            "inserted": 0,
            "already_present": 0,
            "by_classification": {},
            "by_reason": {},
            "unreconciled_remaining": 0,
            "safety_lock": dict(SAFETY_LOCK),
        }

    known_snapshots: set[str] = set()
    if _table_exists(conn, "p35_immutable_predictions"):
        known_snapshots = {
            str(r[0])
            for r in conn.execute("SELECT prediction_id FROM p35_immutable_predictions").fetchall()
        }

    rows = conn.execute(
        """
        SELECT signal_id, settlement_status, net_r_1x, exit_timestamp_utc, settled_at_utc
        FROM cf_expired_signal_settlements
        ORDER BY signal_id ASC
        """
    ).fetchall()

    now_utc = datetime.now(UTC).isoformat()
    inserted = 0
    already_present = 0
    by_classification: dict[str, int] = {}
    by_reason: dict[str, int] = {}

    for signal_id, settlement_status, net_r_1x, exit_ts, settled_ts in rows:
        sid = str(signal_id)
        has_snap = sid in known_snapshots
        ev_status, reason = classify_expired_settlement(settlement_status, net_r_1x, has_snap)
        by_classification[ev_status] = by_classification.get(ev_status, 0) + 1
        by_reason[reason] = by_reason.get(reason, 0) + 1

        event_id = make_learning_event_id(sid, consumer_id, model_version)
        avail_ms = _parse_iso_ms(exit_ts) or _parse_iso_ms(settled_ts)
        fv = "immutable_snapshot_present" if has_snap else feature_version

        cur = conn.execute(
            """
            INSERT OR IGNORE INTO p35_learning_events (
                learning_event_id, outcome_id, consumer_id, model_version,
                feature_version, outcome_available_ms, status, error_detail, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (event_id, sid, consumer_id, model_version, fv, avail_ms, ev_status, reason, now_utc),
        )
        if cur.rowcount == 1:
            inserted += 1
        else:
            already_present += 1

    conn.commit()

    total_tracked = conn.execute(
        "SELECT COUNT(*) FROM p35_learning_events WHERE consumer_id=? AND model_version=?",
        (consumer_id, model_version),
    ).fetchone()[0]
    unreconciled = max(0, len(rows) - int(total_tracked))

    return {
        "status": "RECONCILED_OK" if unreconciled == 0 else "RECONCILIATION_INCOMPLETE",
        "total_settlements": len(rows),
        "inserted": inserted,
        "already_present": already_present,
        "total_tracked_for_consumer": int(total_tracked),
        "unreconciled_remaining": unreconciled,
        "by_classification": dict(sorted(by_classification.items())),
        "by_reason": dict(sorted(by_reason.items())),
        "historical_rows_deleted": 0,
        "fabricated_features_created": 0,
        "reconciled_at_utc": now_utc,
        "safety_lock": dict(SAFETY_LOCK),
    }


def sync_blocker_registry(
    conn: sqlite3.Connection,
    status_overrides: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Upsert all 14 Phase 40 blockers into `p41_blocker_registry` and return summary."""
    ensure_phase41_schema(conn)
    overrides = status_overrides or {}
    now_utc = datetime.now(UTC).isoformat()
    by_status: dict[str, int] = {}

    for item in PHASE40_BLOCKERS:
        bid = item["blocker_id"]
        ov = overrides.get(bid, {})
        st = ov.get("status", item["status"])
        note = ov.get("resolution_note")
        by_status[st] = by_status.get(st, 0) + 1
        conn.execute(
            """
            INSERT INTO p41_blocker_registry (
                blocker_id, category, severity, responsible_party,
                root_cause, evidence_ref, repair_action, status, resolution_note, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(blocker_id) DO UPDATE SET
                category = excluded.category,
                severity = excluded.severity,
                responsible_party = excluded.responsible_party,
                root_cause = excluded.root_cause,
                evidence_ref = excluded.evidence_ref,
                repair_action = excluded.repair_action,
                status = excluded.status,
                resolution_note = COALESCE(excluded.resolution_note, p41_blocker_registry.resolution_note),
                updated_at_utc = excluded.updated_at_utc
            """,
            (
                bid,
                item["category"],
                item["severity"],
                item["responsible_party"],
                item["root_cause"],
                item["evidence_ref"],
                item["repair_action"],
                st,
                note,
                now_utc,
            ),
        )
    conn.commit()
    return {
        "total_blockers": len(PHASE40_BLOCKERS),
        "by_status": dict(sorted(by_status.items())),
        "updated_at_utc": now_utc,
        "safety_lock": dict(SAFETY_LOCK),
    }


def format_moti_phase41_summary(report: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    rec = report.get("reconciliation", {})
    total = rec.get("total_settlements", 0)
    unrec = rec.get("unreconciled_remaining", total)
    free_gb = report.get("disk_free_gb", "unknown")
    blockers = report.get("blocker_summary", {}).get("total_blockers", 14)
    resolved = report.get("blocker_summary", {}).get("by_status", {}).get("RESOLVED_VERIFIED", 0)
    return (
        f"Hi Vishesh! Phase 41 blocker recovery reconciled {total} historical expired signal settlements "
        f"({unrec} unreconciled remaining) with zero deleted losses and zero fabricated features. "
        f"Of {blockers} tracked Phase 40 blockers, {resolved} is RESOLVED_VERIFIED; E: drive remains "
        f"at {free_gb} GB free awaiting your cleanup approval. Live trading remains disabled."
    )
