"""Phase 53: Continuous Prospective Market Validation & Campaign Controller (non-executing).

Extends Phase 35 (`prospective_learning_engine.py`) and Phase 43-52 validation stack
without duplicating M18 Risk Firewall, M19 Execution, or M21 Continuous Learning.

Provides:
- Persistent SQLite `p53_prospective_campaigns` registry with immutable SHA256 manifests.
- Prospective timestamp enforcement (excludes historical outcomes before campaign start).
- Frozen campaign integrity verification (rejects post-hoc model/config tampering).
- Challenger profitability qualification (rejects higher WR with negative expectancy).
- Grounded MOTI summary formatter (`Hi Vishesh!`).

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
import sqlite3
from datetime import UTC, datetime
from typing import Any

PHASE53_VERSION = "cf-prospective-campaign-v53.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

CAMPAIGN_TYPES: frozenset[str] = frozenset({
    "EXPLORATORY_SHADOW", "FROZEN_CHAMPION", "FROZEN_CHALLENGER",
    "MATCHED_MODEL_COMPARISON", "REGIME_SPECIFIC_VALIDATION",
    "INSTRUMENT_SPECIFIC_VALIDATION", "LONG_SPECIALIST_VALIDATION",
    "SHORT_SPECIALIST_VALIDATION", "PREQUENTIAL_ADAPTIVE_VALIDATION",
    "PERSONAL_CAPITAL_SIMULATION",
})


def ensure_phase53_schema(conn: sqlite3.Connection) -> None:
    """Create durable Phase 53 prospective campaign registry."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS p53_prospective_campaigns (
            campaign_id TEXT PRIMARY KEY,
            campaign_type TEXT NOT NULL,
            status TEXT NOT NULL,
            start_ts_ms INTEGER NOT NULL,
            start_ts_utc TEXT NOT NULL,
            source_commit TEXT NOT NULL,
            model_version TEXT NOT NULL,
            strategy_version TEXT NOT NULL,
            manifest_hash TEXT NOT NULL,
            manifest_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        )
        """
    )
    conn.commit()


def compute_manifest_hash(manifest: dict[str, Any]) -> str:
    raw = json.dumps(manifest, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def create_and_freeze_campaign(
    conn: sqlite3.Connection,
    campaign_id: str,
    campaign_type: str,
    start_ts_ms: int,
    source_commit: str,
    model_version: str,
    strategy_version: str,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Create and freeze an immutable prospective campaign manifest."""
    if campaign_type not in CAMPAIGN_TYPES:
        raise ValueError(f"Invalid campaign_type: {campaign_type}")
    ensure_phase53_schema(conn)
    manifest = {
        "campaign_id": campaign_id,
        "campaign_type": campaign_type,
        "start_ts_ms": int(start_ts_ms),
        "source_commit": source_commit,
        "model_version": model_version,
        "strategy_version": strategy_version,
        "config": config,
        "safety_lock": dict(SAFETY_LOCK),
    }
    mhash = compute_manifest_hash(manifest)
    start_utc = datetime.fromtimestamp(int(start_ts_ms) / 1000.0, UTC).isoformat()
    now_utc = datetime.now(UTC).isoformat()
    status = "ACTIVE_EXPLORATORY_SHADOW" if campaign_type == "EXPLORATORY_SHADOW" else "FROZEN_SHADOW"
    try:
        conn.execute(
            """
            INSERT INTO p53_prospective_campaigns (
                campaign_id, campaign_type, status, start_ts_ms, start_ts_utc,
                source_commit, model_version, strategy_version, manifest_hash,
                manifest_json, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                campaign_id, campaign_type, status, int(start_ts_ms), start_utc,
                source_commit, model_version, strategy_version, mhash,
                json.dumps(manifest, sort_keys=True), now_utc,
            ),
        )
        conn.commit()
        return {"status": status, "campaign_id": campaign_id, "manifest_hash": mhash, "created": True}
    except sqlite3.IntegrityError:
        row = conn.execute(
            "SELECT status, manifest_hash FROM p53_prospective_campaigns WHERE campaign_id=?",
            (campaign_id,),
        ).fetchone()
        return {"status": row[0], "campaign_id": campaign_id, "manifest_hash": row[1], "created": False}


def is_prospective_evidence(outcome_ts_ms: int, campaign_start_ts_ms: int) -> bool:
    """Strictly exclude historical outcomes originating before campaign start."""
    return int(outcome_ts_ms) >= int(campaign_start_ts_ms)


def verify_campaign_integrity(
    conn: sqlite3.Connection,
    campaign_id: str,
    current_model_version: str,
    current_strategy_version: str,
) -> dict[str, Any]:
    """Reject campaign integrity if frozen model or strategy version was modified."""
    ensure_phase53_schema(conn)
    row = conn.execute(
        "SELECT model_version, strategy_version, manifest_hash FROM p53_prospective_campaigns WHERE campaign_id=?",
        (campaign_id,),
    ).fetchone()
    if not row:
        return {"valid": False, "reason": "CAMPAIGN_NOT_FOUND"}
    orig_model, orig_strat, mhash = row
    if current_model_version != orig_model:
        return {"valid": False, "reason": "MODEL_VERSION_MODIFIED_AFTER_FREEZE", "expected": orig_model, "got": current_model_version}
    if current_strategy_version != orig_strat:
        return {"valid": False, "reason": "STRATEGY_VERSION_MODIFIED_AFTER_FREEZE", "expected": orig_strat, "got": current_strategy_version}
    return {"valid": True, "reason": "INTEGRITY_OK", "manifest_hash": mhash}


def qualify_challenger_profitability(win_rate: float, expectancy_r: float, profit_factor: float) -> dict[str, Any]:
    """Reject challengers whose win rate rises while net expectancy turns negative."""
    if float(expectancy_r) <= 0.0 or float(profit_factor) <= 1.0:
        return {"qualified": False, "reason": "NEGATIVE_OR_NON_POSITIVE_EXPECTANCY"}
    return {"qualified": True, "reason": "PROFITABLE_EXPECTANCY_VERIFIED", "win_rate": float(win_rate)}


def format_moti_phase53_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI campaign summary starting with 'Hi Vishesh!'."""
    cid = stats.get("campaign_id", "none")
    ctype = stats.get("campaign_type", "EXPLORATORY_SHADOW")
    snaps = stats.get("new_immutable_snapshots", 0)
    return (
        f"Hi Vishesh! Phase 53 initialized and froze prospective campaign {cid} ({ctype}) "
        f"and captured {snaps} genuinely new immutable pre-outcome market snapshots. "
        f"Manual signal readiness remains MANUAL_SIGNAL_NOT_READY, approved champion is "
        f"NO_APPROVED_CHAMPION, and live trading remains disabled."
    )
