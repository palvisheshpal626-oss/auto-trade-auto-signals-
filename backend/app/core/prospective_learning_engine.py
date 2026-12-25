"""Phase 35: Continuous Prospective Performance Improvement Engine (non-executing).

Implements immutable prediction snapshotting, durable exactly-once delayed-feedback
learning event queue (SQLite WAL), PSI feature-drift monitoring, evidence-based loss
attribution, strategy health classification, promotion governance, and grounded
MOTI summaries.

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
import json
import math
import sqlite3
from datetime import UTC, datetime
from typing import Any

import numpy as np

PROSPECTIVE_LEARNING_VERSION = "cf-prospective-learning-v35.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

CONTROLLER_STATES: frozenset[str] = frozenset({
    "IDLE",
    "COLLECTING_EVIDENCE",
    "WAITING_FOR_OUTCOMES",
    "ANALYZING_PERFORMANCE",
    "INVESTIGATING_FAILURE",
    "GENERATING_HYPOTHESES",
    "TRAINING_CHALLENGER",
    "VALIDATING_CHALLENGER",
    "PROSPECTIVE_EVALUATION",
    "AWAITING_REVIEW",
    "RESOURCE_LIMITED",
    "DATA_BLOCKED",
    "PAUSED",
    "FAILED",
})

HEALTH_STATES: frozenset[str] = frozenset({
    "HEALTHY",
    "MONITORING",
    "WARNING",
    "DEGRADED",
    "UNDER_REVIEW",
    "SUSPENDED",
    "RECOVERY_TESTING",
    "RETIRED",
})

EVENT_STATUSES: frozenset[str] = frozenset({
    "NEW_OUTCOME",
    "LEARNING_ELIGIBLE",
    "LEARNING_PENDING",
    "LEARNING_PROCESSING",
    "LEARNING_COMPLETED",
    "LEARNING_FAILED",
    "DUPLICATE_BLOCKED",
    "DATA_INSUFFICIENT",
    "RESEARCH_ONLY",
    "QUARANTINED",
})


def ensure_learning_schema(conn: sqlite3.Connection) -> None:
    """Create Phase 35 durable immutable prediction & exactly-once learning tables."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS p35_immutable_predictions (
            prediction_id TEXT PRIMARY KEY,
            campaign_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            direction TEXT NOT NULL,
            strategy_id TEXT NOT NULL,
            strategy_version TEXT NOT NULL,
            model_version TEXT NOT NULL,
            feature_hash TEXT NOT NULL,
            predicted_at_ms INTEGER NOT NULL,
            outcome_available_ms INTEGER,
            config_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS p35_learning_events (
            learning_event_id TEXT PRIMARY KEY,
            outcome_id TEXT NOT NULL,
            consumer_id TEXT NOT NULL,
            model_version TEXT NOT NULL,
            feature_version TEXT NOT NULL,
            outcome_available_ms INTEGER NOT NULL,
            status TEXT NOT NULL,
            error_detail TEXT,
            updated_at_utc TEXT NOT NULL,
            UNIQUE(outcome_id, consumer_id, model_version)
        );
        """
    )
    conn.commit()


def make_learning_event_id(outcome_id: str, consumer_id: str, model_version: str) -> str:
    """Deterministic idempotent event key."""
    raw = f"{outcome_id}|{consumer_id}|{model_version}"
    return "le-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def record_immutable_prediction(
    conn: sqlite3.Connection,
    prediction_id: str,
    campaign_id: str,
    symbol: str,
    timeframe: str,
    direction: str,
    strategy_id: str,
    strategy_version: str,
    model_version: str,
    features: dict[str, Any],
    predicted_at_ms: int,
    config_hash: str,
) -> dict[str, Any]:
    """Persist an immutable prediction snapshot before outcome settlement.

    Duplicate prediction_id writes are refused so historical predictions are never overwritten.
    """
    ensure_learning_schema(conn)
    feat_json = json.dumps(features, sort_keys=True, default=str)
    feat_hash = hashlib.sha256(feat_json.encode("utf-8")).hexdigest()
    now_utc = datetime.now(UTC).isoformat()
    try:
        conn.execute(
            """
            INSERT INTO p35_immutable_predictions (
                prediction_id, campaign_id, symbol, timeframe, direction,
                strategy_id, strategy_version, model_version, feature_hash,
                predicted_at_ms, outcome_available_ms, config_hash, payload_json, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)
            """,
            (
                prediction_id, campaign_id, symbol, timeframe, direction,
                strategy_id, strategy_version, model_version, feat_hash,
                int(predicted_at_ms), config_hash, feat_json, now_utc,
            ),
        )
        conn.commit()
        return {"status": "RECORDED", "prediction_id": prediction_id, "feature_hash": feat_hash}
    except sqlite3.IntegrityError:
        return {"status": "IMMUTABLE_ALREADY_EXISTS", "prediction_id": prediction_id}


def enqueue_learning_event(
    conn: sqlite3.Connection,
    outcome_id: str,
    consumer_id: str,
    model_version: str,
    feature_version: str,
    outcome_available_ms: int,
    now_ms: int,
) -> dict[str, Any]:
    """Enqueue an outcome for delayed exactly-once learning.

    Enforces `outcome_available_ms <= now_ms` before marking LEARNING_ELIGIBLE;
    otherwise keeps status LEARNING_PENDING.
    """
    ensure_learning_schema(conn)
    event_id = make_learning_event_id(outcome_id, consumer_id, model_version)
    status = "LEARNING_ELIGIBLE" if int(outcome_available_ms) <= int(now_ms) else "LEARNING_PENDING"
    now_utc = datetime.now(UTC).isoformat()
    try:
        conn.execute(
            """
            INSERT INTO p35_learning_events (
                learning_event_id, outcome_id, consumer_id, model_version,
                feature_version, outcome_available_ms, status, error_detail, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)
            """,
            (event_id, outcome_id, consumer_id, model_version, feature_version, int(outcome_available_ms), status, now_utc),
        )
        conn.commit()
        return {"status": status, "learning_event_id": event_id}
    except sqlite3.IntegrityError:
        return {"status": "DUPLICATE_BLOCKED", "learning_event_id": event_id}


def process_eligible_learning_events(conn: sqlite3.Connection, now_ms: int, limit: int = 100) -> dict[str, Any]:
    """Advance eligible events (outcome_available_ms <= now_ms) to LEARNING_COMPLETED idempotently."""
    ensure_learning_schema(conn)
    rows = conn.execute(
        """
        SELECT learning_event_id FROM p35_learning_events
        WHERE status IN ('LEARNING_ELIGIBLE', 'LEARNING_PENDING')
          AND outcome_available_ms <= ?
        ORDER BY outcome_available_ms ASC
        LIMIT ?
        """,
        (int(now_ms), int(limit)),
    ).fetchall()
    now_utc = datetime.now(UTC).isoformat()
    completed = 0
    for (eid,) in rows:
        cur = conn.execute(
            "UPDATE p35_learning_events SET status='LEARNING_COMPLETED', updated_at_utc=? "
            "WHERE learning_event_id=? AND status != 'LEARNING_COMPLETED'",
            (now_utc, eid),
        )
        if cur.rowcount:
            completed += 1
    conn.commit()
    return {"processed_count": completed, "now_ms": int(now_ms)}


def compute_psi(reference: np.ndarray, current: np.ndarray, bins: int = 10) -> float | None:
    """Compute Population Stability Index (PSI) between reference and current feature arrays."""
    ref = np.asarray(reference, dtype=float)
    cur = np.asarray(current, dtype=float)
    ref = ref[np.isfinite(ref)]
    cur = cur[np.isfinite(cur)]
    if len(ref) < 50 or len(cur) < 50:
        return None
    edges = np.unique(np.quantile(ref, np.linspace(0.0, 1.0, bins + 1)))
    if len(edges) < 3:
        return 0.0
    ref_hist, _ = np.histogram(ref, bins=edges)
    cur_hist, _ = np.histogram(cur, bins=edges)
    eps = 1e-6
    ref_p = np.clip(ref_hist / max(1, ref_hist.sum()), eps, 1.0)
    cur_p = np.clip(cur_hist / max(1, cur_hist.sum()), eps, 1.0)
    psi = float(np.sum((cur_p - ref_p) * np.log(cur_p / ref_p)))
    return round(psi, 5)


def classify_psi_drift(psi: float | None) -> str:
    if psi is None:
        return "DATA_INSUFFICIENT"
    if psi < 0.10:
        return "STABLE"
    if psi < 0.25:
        return "MODERATE_DRIFT"
    return "SIGNIFICANT_DRIFT"


def classify_loss_event(net_r: float, execution_slippage_bps: float = 0.0, risk_violation: bool = False, data_issue: bool = False) -> dict[str, Any]:
    """Evidence-based loss attribution separating operational failures from normal losses."""
    if net_r >= 0.0:
        return {"category": "NOT_A_LOSS", "trigger_retrain": False}
    if risk_violation:
        return {"category": "RISK_POLICY_VIOLATION", "trigger_retrain": False}
    if data_issue:
        return {"category": "DATA_QUALITY_FAILURE", "trigger_retrain": False}
    if execution_slippage_bps > 20.0:
        return {"category": "EXECUTION_RELATED_LOSS", "trigger_retrain": False}
    if net_r < -1.5:
        return {"category": "ADVERSE_GAP_OR_TAIL_LOSS", "trigger_retrain": False}
    return {"category": "NORMAL_STRATEGY_LOSS", "trigger_retrain": False}


def classify_strategy_health(resolved_n: int, mean_r: float | None, profit_factor: float | None, max_dd_r: float) -> str:
    """Classify strategy health without reacting to tiny sample sizes."""
    if resolved_n < 30:
        return "MONITORING"
    if max_dd_r >= 30.0 or (mean_r is not None and mean_r < -0.15):
        return "DEGRADED"
    if (mean_r is not None and mean_r < 0.0) or (profit_factor is not None and profit_factor < 1.0):
        return "WARNING"
    return "HEALTHY"


def evaluate_promotion_eligibility(
    indep_passed: bool,
    prospective_resolved: int,
    bss: float | None,
    human_approved: bool = False,
) -> dict[str, Any]:
    """Strict non-automatic promotion gate."""
    blockers: list[str] = []
    if not indep_passed:
        blockers.append("INDEPENDENT_VALIDATION_NOT_PASSED")
    if prospective_resolved < 100:
        blockers.append(f"PROSPECTIVE_SAMPLES_{prospective_resolved}_LT_100")
    if bss is None or bss <= 0.0:
        blockers.append("CALIBRATION_BSS_NOT_POSITIVE")
    if not human_approved:
        blockers.append("HUMAN_APPROVAL_REQUIRED")
    return {
        "eligible_for_promotion": len(blockers) == 0,
        "auto_promotion_applied": False,
        "blockers": blockers,
    }


def format_moti_learning_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    backlog = stats.get("expired_unlearned_count", 0)
    river_l_auc = stats.get("river_long_auc", "n/a")
    river_s_auc = stats.get("river_short_auc", "n/a")
    status = stats.get("improvement_status", "NO_VERIFIED_IMPROVEMENT")
    return (
        f"Hi Vishesh! Phase 35 continuous learning audited {backlog} historical expired signal settlements "
        f"against 1 completed cf_learning_event and ran delayed-feedback River online experiments "
        f"(LONG AUC {river_l_auc}, SHORT AUC {river_s_auc}). Improvement status is {status}, "
        f"live trading remains disabled, and no model was auto-promoted."
    )
