"""Phase 29 Advanced Strategy Research, Adaptive Holding Periods & Tournament Engine.

Version: cf-strategy-tournament-v29.0.0

Implements:
- Immutable SHA-256 strategy registry & 13-state lifecycle (`cf_adv_strategy_registry`)
- Adaptive holding-period policy separating entry expiry from post-entry max hold
- Fair strategy tournament ranking (NEVER treats score as win probability)
- Directional conflict resolver (returns WAIT on conflicting simultaneous signals)
- Safe suspension guard (never auto-reactivates a suspended strategy)
- Persistent tournament run ledger (`cf_strategy_tournament_runs`)
- Grounded MOTI summary ("Hi Vishesh!")

Safety lock (non-overridable):
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = "DATA_ONLY"
- min_reward_risk = 1.80
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime
from typing import Any

TOURNAMENT_VERSION = "cf-strategy-tournament-v29.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
}

STRATEGY_LIFECYCLE = frozenset(
    {
        "PROPOSED",
        "IMPLEMENTED",
        "DATA_BLOCKED",
        "RESEARCHING",
        "REJECTED",
        "HISTORICALLY_PROMISING",
        "INDEPENDENTLY_VALIDATED",
        "SHADOW_VALIDATING",
        "CHALLENGER",
        "APPROVED",
        "DEGRADED",
        "SUSPENDED",
        "RETIRED",
    }
)

HORIZON_POLICY_BASE: dict[str, dict[str, float]] = {
    "M5": {"entry_expiry_h": 0.25, "expected_hold_h": 1.0, "max_hold_h": 2.0},
    "M15": {"entry_expiry_h": 1.0, "expected_hold_h": 4.0, "max_hold_h": 12.0},
    "H1": {"entry_expiry_h": 3.0, "expected_hold_h": 12.0, "max_hold_h": 24.0},
    "H4": {"entry_expiry_h": 8.0, "expected_hold_h": 48.0, "max_hold_h": 120.0},
    "D1": {"entry_expiry_h": 24.0, "expected_hold_h": 120.0, "max_hold_h": 336.0},
}

TOURNAMENT_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_adv_strategy_registry (
    strategy_key TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    strategy_version TEXT NOT NULL,
    strategy_family TEXT NOT NULL,
    direction_scope TEXT NOT NULL,
    configuration_hash TEXT NOT NULL,
    lifecycle_status TEXT NOT NULL,
    expectancy_1x_r REAL,
    expectancy_2x_r REAL,
    win_rate_pct REAL,
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cf_strategy_tournament_runs (
    run_id TEXT PRIMARY KEY,
    dataset_ref TEXT NOT NULL,
    total_candidates INTEGER NOT NULL,
    eligible_count INTEGER NOT NULL,
    best_candidate TEXT,
    payload_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
);
"""


def ensure_tournament_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(TOURNAMENT_SCHEMA_SQL)
    conn.commit()


def strategy_config_hash(config: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def select_holding_period_policy(timeframe: str, *, vol_ratio: float = 1.0) -> dict[str, Any]:
    """Separate entry expiration from post-entry max hold; compress slightly in extreme vol."""
    tf = timeframe.upper().strip()
    base = HORIZON_POLICY_BASE.get(tf, HORIZON_POLICY_BASE["H1"])
    scale = 0.75 if vol_ratio >= 2.0 else (1.15 if vol_ratio <= 0.7 else 1.0)
    return {
        "timeframe": tf,
        "vol_ratio": round(float(vol_ratio), 3),
        "entry_expiry_hours": round(base["entry_expiry_h"], 2),
        "expected_hold_hours": round(base["expected_hold_h"] * scale, 2),
        "max_hold_hours": round(base["max_hold_h"] * scale, 2),
        "note": "Expected duration is an estimate, not a guaranteed exit time.",
    }


def resolve_directional_conflict(signals: list[dict[str, Any]]) -> dict[str, Any]:
    """Return WAIT when credible simultaneous LONG and SHORT signals conflict."""
    dirs = {str(s.get("direction", "")).upper() for s in signals if str(s.get("direction", "")).upper() in ("LONG", "SHORT", "BUY", "SELL")}
    has_long = bool(dirs & {"LONG", "BUY"})
    has_short = bool(dirs & {"SHORT", "SELL"})
    if has_long and has_short:
        return {"final_direction": "WAIT", "conflict": True, "reason": "DIRECTIONAL_CONFLICT_LONG_AND_SHORT"}
    if has_long:
        return {"final_direction": "LONG", "conflict": False, "reason": "CONSENSUS_LONG"}
    if has_short:
        return {"final_direction": "SHORT", "conflict": False, "reason": "CONSENSUS_SHORT"}
    return {"final_direction": "WAIT", "conflict": False, "reason": "NO_DIRECTIONAL_SIGNAL"}


def can_reactivate_strategy(
    current_status: str,
    *,
    root_cause_fixed: bool = False,
    independent_validation_passed: bool = False,
    governance_approved: bool = False,
) -> dict[str, Any]:
    if current_status != "SUSPENDED":
        return {"allowed": True, "reason": f"Status {current_status} is not SUSPENDED."}
    if root_cause_fixed and independent_validation_passed and governance_approved:
        return {"allowed": True, "reason": "All reactivation governance conditions satisfied."}
    return {"allowed": False, "reason": "SUSPENDED strategy requires repair, independent validation, and governance approval."}


def rank_tournament_entries(entries: list[dict[str, Any]], *, min_trades: int = 30) -> list[dict[str, Any]]:
    """Rank candidates by risk- & cost-adjusted expectancy (NOT win rate alone)."""
    scored: list[dict[str, Any]] = []
    for e in entries:
        n = int(e.get("trades", 0))
        e1 = float(e.get("expectancy_1x_r") or -999.0)
        e2 = float(e.get("expectancy_2x_r") or -999.0)
        dd = max(1.0, float(e.get("max_dd_r") or 100.0))
        eligible = (n >= min_trades and e1 > 0.0 and e2 > 0.0)
        # Composite research score (explicitly NOT a probability)
        score = (e1 * 0.5 + e2 * 0.5) - (dd / max(n, 1)) * 0.1 if n >= min_trades else -999.0
        scored.append({
            **e,
            "eligible_challenger": eligible,
            "tournament_score": round(score, 5),
            "score_is_probability": False,
        })
    scored.sort(key=lambda x: (x["eligible_challenger"], x["tournament_score"]), reverse=True)
    for rank, row in enumerate(scored, start=1):
        row["rank"] = rank
    return scored


def register_tournament_run(
    conn: sqlite3.Connection,
    *,
    dataset_ref: str,
    ranked_entries: list[dict[str, Any]],
) -> dict[str, Any]:
    ensure_tournament_schema(conn)
    run_id = f"trn-{uuid.uuid4().hex[:10]}"
    now_utc = datetime.now(UTC).isoformat()
    elig = sum(1 for r in ranked_entries if r.get("eligible_challenger"))
    best = ranked_entries[0]["label"] if ranked_entries else None
    conn.execute(
        """
        INSERT INTO cf_strategy_tournament_runs (run_id, dataset_ref, total_candidates, eligible_count, best_candidate, payload_json, created_at_utc)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (run_id, dataset_ref, len(ranked_entries), elig, best, json.dumps(ranked_entries), now_utc),
    )
    conn.commit()
    return {"run_id": run_id, "total_candidates": len(ranked_entries), "eligible_count": elig, "best_candidate": best}


def build_moti_strategy_summary(
    *,
    total_candidates: int,
    eligible_count: int,
    best_label: str,
    best_exp_1x: float | None,
    best_horizon_h: int,
) -> str:
    return (
        f"Hi Vishesh! The Phase 29 strategy tournament evaluated {total_candidates} strategy-direction candidates; "
        f"{eligible_count} qualified as cost-robust challengers. "
        f"Top relative candidate was {best_label} (1.0x expectancy {best_exp_1x}R), "
        f"and the best tested holding horizon was {best_horizon_h}h. "
        f"Live trading remains disabled and 60/70/80% targets are not yet achieved."
    )
