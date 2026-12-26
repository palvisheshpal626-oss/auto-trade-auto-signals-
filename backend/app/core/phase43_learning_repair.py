"""Phase 43: Economic Settlement Repair, Learning Backlog Worker & Trade Forensics (non-executing).

Extends Phase 35 (`prospective_learning_engine.py`) and Phase 41 (`phase41_recovery.py`)
without replacing M21, M18 Risk Firewall, or authoritative live trading code.

Provides:
- Exact `Decimal` linear trade & partial-exit economic settlement (no slippage double-count).
- Durable append-only `p43_settlement_ledger` & `p43_settlement_corrections` tables.
- Durable `p43_trade_forensics` table separating verified facts from research hypotheses.
- Strict direction vs outcome separation (never overwrites LONG/SHORT with REJECTED/EXPIRED).
- Valid lifecycle transition guard (`is_valid_lifecycle_transition`).
- Idempotent backlog worker re-settling/classifying all `cf_expired_signal_settlements`
  with zero deleted losses and zero fabricated feature snapshots.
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
import math
import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

PHASE43_VERSION = "cf-learning-repair-v43.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

VALID_OUTCOMES: frozenset[str] = frozenset({
    "WIN", "LOSS", "BREAK_EVEN", "NOT_TRIGGERED",
    "UNRESOLVED", "AMBIGUOUS", "DATA_UNAVAILABLE",
})

EVIDENCE_LEVELS: frozenset[str] = frozenset({
    "VERIFIED", "SUPPORTED_ASSOCIATION", "RESEARCH_HYPOTHESIS", "INSUFFICIENT_EVIDENCE",
})

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "CREATED": frozenset({"WAITING_FOR_CONFIRMATION", "WAITING_FOR_ENTRY", "INVALIDATED", "CANCELLED"}),
    "WAITING_FOR_CONFIRMATION": frozenset({"WAITING_FOR_ENTRY", "INVALIDATED", "EXPIRED_UNTRIGGERED", "CANCELLED"}),
    "WAITING_FOR_ENTRY": frozenset({"ENTRY_TRIGGERED", "PARTIALLY_FILLED", "EXPIRED_UNTRIGGERED", "CANCELLED", "INVALIDATED"}),
    "ENTRY_TRIGGERED": frozenset({"ACTIVE", "PARTIALLY_FILLED", "CANCELLED"}),
    "PARTIALLY_FILLED": frozenset({"ACTIVE", "PARTIALLY_CLOSED", "CLOSED", "RECONCILIATION_REQUIRED"}),
    "ACTIVE": frozenset({"PARTIALLY_CLOSED", "TP1_REACHED", "TP2_REACHED", "TP3_REACHED", "STOP_LOSS_REACHED", "TIME_EXIT", "CLOSED"}),
    "PARTIALLY_CLOSED": frozenset({"TP2_REACHED", "TP3_REACHED", "STOP_LOSS_REACHED", "TIME_EXIT", "CLOSED"}),
    "TP1_REACHED": frozenset({"PARTIALLY_CLOSED", "TP2_REACHED", "TP3_REACHED", "STOP_LOSS_REACHED", "TIME_EXIT", "CLOSED"}),
    "TP2_REACHED": frozenset({"PARTIALLY_CLOSED", "TP3_REACHED", "STOP_LOSS_REACHED", "TIME_EXIT", "CLOSED"}),
    "TP3_REACHED": frozenset({"CLOSED", "SETTLEMENT_PENDING"}),
    "STOP_LOSS_REACHED": frozenset({"CLOSED", "SETTLEMENT_PENDING"}),
    "TIME_EXIT": frozenset({"CLOSED", "SETTLEMENT_PENDING"}),
    "CLOSED": frozenset({"SETTLEMENT_PENDING", "SETTLED", "RECONCILIATION_REQUIRED"}),
    "SETTLEMENT_PENDING": frozenset({"SETTLED", "RECONCILIATION_REQUIRED"}),
    "SETTLED": frozenset({"RECONCILIATION_REQUIRED"}),
    "EXPIRED_UNTRIGGERED": frozenset({"SETTLED", "RECONCILIATION_REQUIRED"}),
    "INVALIDATED": frozenset({"SETTLED"}),
    "CANCELLED": frozenset({"SETTLED"}),
    "RECONCILIATION_REQUIRED": frozenset({"SETTLED", "CLOSED"}),
}


def is_valid_lifecycle_transition(from_state: str, to_state: str) -> bool:
    return to_state in ALLOWED_TRANSITIONS.get(from_state, frozenset())


def settle_linear_trade(
    direction: str,
    entry_price: str | float | Decimal,
    exit_price: str | float | Decimal,
    quantity: str | float | Decimal,
    contract_multiplier: str | float | Decimal = "1",
    total_costs: str | float | Decimal = "0",
    funding_received: str | float | Decimal = "0",
    initial_risk_amount: str | float | Decimal | None = None,
    be_tolerance: str | float | Decimal = "0.0001",
) -> dict[str, Any]:
    """Exact Decimal linear contract economic settlement."""
    d = direction.upper()
    if d not in {"LONG", "SHORT"}:
        raise ValueError(f"Direction must be LONG or SHORT, got {direction}")
    ep = Decimal(str(entry_price))
    xp = Decimal(str(exit_price))
    qty = Decimal(str(quantity))
    mult = Decimal(str(contract_multiplier))
    costs = Decimal(str(total_costs))
    f_recv = Decimal(str(funding_received))
    tol = Decimal(str(be_tolerance))

    if d == "LONG":
        gross = (xp - ep) * qty * mult
    else:
        gross = (ep - xp) * qty * mult
    net = gross - costs + f_recv

    if abs(net) <= tol:
        outcome = "BREAK_EVEN"
    elif net > 0:
        outcome = "WIN"
    else:
        outcome = "LOSS"

    net_r: float | None = None
    if initial_risk_amount is not None:
        r_amt = Decimal(str(initial_risk_amount))
        if r_amt > 0:
            net_r = float((net / r_amt).quantize(Decimal("0.0001")))

    return {
        "direction": d,
        "gross_pnl": str(gross.quantize(Decimal("0.0001"))),
        "net_pnl": str(net.quantize(Decimal("0.0001"))),
        "total_costs": str(costs.quantize(Decimal("0.0001"))),
        "funding_received": str(f_recv.quantize(Decimal("0.0001"))),
        "outcome": outcome,
        "net_r": net_r,
    }


def settle_partial_exit_trade(
    direction: str,
    entry_price: str | float | Decimal,
    exits: list[tuple[str | float | Decimal, str | float | Decimal]],
    contract_multiplier: str | float | Decimal = "1",
    total_costs: str | float | Decimal = "0",
    funding_received: str | float | Decimal = "0",
    be_tolerance: str | float | Decimal = "0.0001",
) -> dict[str, Any]:
    """Exact quantity-weighted Decimal settlement across partial exits."""
    d = direction.upper()
    if d not in {"LONG", "SHORT"}:
        raise ValueError(f"Direction must be LONG or SHORT, got {direction}")
    ep = Decimal(str(entry_price))
    mult = Decimal(str(contract_multiplier))
    gross = Decimal("0")
    total_qty = Decimal("0")
    for qty_raw, px_raw in exits:
        q = Decimal(str(qty_raw))
        px = Decimal(str(px_raw))
        leg = ((px - ep) if d == "LONG" else (ep - px)) * q * mult
        gross += leg
        total_qty += q
    costs = Decimal(str(total_costs))
    f_recv = Decimal(str(funding_received))
    net = gross - costs + f_recv
    tol = Decimal(str(be_tolerance))
    if abs(net) <= tol:
        outcome = "BREAK_EVEN"
    elif net > 0:
        outcome = "WIN"
    else:
        outcome = "LOSS"
    return {
        "direction": d,
        "closed_quantity": str(total_qty),
        "gross_pnl": str(gross.quantize(Decimal("0.0001"))),
        "net_pnl": str(net.quantize(Decimal("0.0001"))),
        "outcome": outcome,
    }


def ensure_phase43_schema(conn: sqlite3.Connection) -> None:
    """Create append-only Phase 43 settlement ledger, correction ledger, and trade forensics tables."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS p43_settlement_ledger (
            settlement_id TEXT PRIMARY KEY,
            signal_id TEXT NOT NULL UNIQUE,
            evaluation_population TEXT NOT NULL,
            instrument TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            direction TEXT NOT NULL,
            strategy_id TEXT NOT NULL,
            original_settlement_status TEXT NOT NULL,
            economic_outcome TEXT NOT NULL,
            gross_r REAL,
            net_r_1x REAL,
            net_r_2x REAL,
            mae_r REAL,
            mfe_r REAL,
            feature_snapshot_status TEXT NOT NULL,
            learning_eligibility TEXT NOT NULL,
            settlement_version TEXT NOT NULL,
            outcome_available_utc TEXT,
            settled_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS p43_settlement_corrections (
            correction_id TEXT PRIMARY KEY,
            settlement_id TEXT NOT NULL,
            original_outcome TEXT NOT NULL,
            corrected_outcome TEXT NOT NULL,
            reason TEXT NOT NULL,
            evidence_ref TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS p43_trade_forensics (
            forensic_id TEXT PRIMARY KEY,
            signal_id TEXT NOT NULL UNIQUE,
            direction TEXT NOT NULL,
            economic_outcome TEXT NOT NULL,
            failure_category TEXT NOT NULL,
            evidence_level TEXT NOT NULL,
            rationale TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );
        """
    )
    conn.commit()


def record_settlement_correction(
    conn: sqlite3.Connection,
    settlement_id: str,
    original_outcome: str,
    corrected_outcome: str,
    reason: str,
    evidence_ref: str,
) -> dict[str, Any]:
    """Append-only correction record preserving the original settlement untouched."""
    ensure_phase43_schema(conn)
    now_utc = datetime.now(UTC).isoformat()
    cid = "corr-" + hashlib.sha256(f"{settlement_id}|{corrected_outcome}|{reason}".encode("utf-8")).hexdigest()[:14]
    conn.execute(
        """
        INSERT OR IGNORE INTO p43_settlement_corrections (
            correction_id, settlement_id, original_outcome, corrected_outcome,
            reason, evidence_ref, created_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (cid, settlement_id, original_outcome, corrected_outcome, reason, evidence_ref, now_utc),
    )
    conn.commit()
    return {"correction_id": cid, "settlement_id": settlement_id, "original_preserved": True}


def classify_forensic_record(
    settlement_status: str,
    net_r_1x: float | None,
    mae_r: float | None,
    mfe_r: float | None,
) -> tuple[str, str, str, str, str]:
    """Return (economic_outcome, learning_eligibility, failure_category, evidence_level, rationale)."""
    st = (settlement_status or "").upper()
    if st.startswith("MISSED_"):
        return (
            "NOT_TRIGGERED",
            "EXPIRED_UNTRIGGERED",
            "UNKNOWN_CAUSE",
            "VERIFIED",
            f"Original record {st}: limit/entry condition expired untriggered; excluded from realized-loss training.",
        )
    if st.startswith("TIME_EXIT_"):
        r_val = float(net_r_1x) if (net_r_1x is not None and math.isfinite(float(net_r_1x))) else None
        if r_val is None:
            return (
                "DATA_UNAVAILABLE",
                "INSUFFICIENT_MARKET_DATA",
                "DATA_QUALITY_FAILURE",
                "VERIFIED",
                "TIME_EXIT row lacks finite net_r_1x.",
            )
        if st == "TIME_EXIT_PROFIT" or r_val > 0.02:
            return (
                "WIN",
                "MISSING_FEATURE_SNAPSHOT",
                "UNKNOWN_CAUSE",
                "VERIFIED",
                f"Time-exit closed positive ({r_val:.4f}R net 1x), but original causal feature snapshot is missing.",
            )
        if st == "TIME_EXIT_FLAT" or abs(r_val) <= 0.02:
            return (
                "BREAK_EVEN",
                "MISSING_FEATURE_SNAPSHOT",
                "HOLDING_PERIOD_MISMATCH",
                "SUPPORTED_ASSOCIATION",
                f"Time-exit closed near flat ({r_val:.4f}R net 1x); original feature snapshot missing.",
            )
        # Loss case
        if mae_r is not None and mfe_r is not None and mfe_r >= 1.0 and r_val < 0:
            return (
                "LOSS",
                "MISSING_FEATURE_SNAPSHOT",
                "HOLDING_PERIOD_MISMATCH",
                "RESEARCH_HYPOTHESIS",
                f"Reached MFE={mfe_r:.2f}R before closing negative ({r_val:.4f}R); candidate for exit-policy research.",
            )
        return (
            "LOSS",
            "MISSING_FEATURE_SNAPSHOT",
            "NORMAL_STRATEGY_LOSS",
            "INSUFFICIENT_EVIDENCE",
            f"Time-exit closed negative ({r_val:.4f}R net 1x); original feature snapshot missing so root cause stays unverified.",
        )
    return (
        "AMBIGUOUS",
        "AMBIGUOUS_PRICE_PATH",
        "UNKNOWN_CAUSE",
        "INSUFFICIENT_EVIDENCE",
        f"Unrecognized settlement status: {st or 'EMPTY'}",
    )


def run_phase43_backlog_settlement_and_forensics(
    conn: sqlite3.Connection,
    evaluation_population: str = "PROSPECTIVE_SHADOW",
) -> dict[str, Any]:
    """Idempotently populate `p43_settlement_ledger` and `p43_trade_forensics` from `cf_expired_signal_settlements`."""
    ensure_phase43_schema(conn)
    has_exp = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cf_expired_signal_settlements'"
    ).fetchone()
    if not has_exp:
        return {"status": "TABLE_MISSING", "total_inspected": 0, "inserted": 0, "already_present": 0}

    has_snaps = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='p35_immutable_predictions'"
    ).fetchone()
    known_snaps = (
        {str(r[0]) for r in conn.execute("SELECT prediction_id FROM p35_immutable_predictions").fetchall()}
        if has_snaps else set()
    )

    rows = conn.execute(
        """
        SELECT signal_id, instrument, timeframe, direction, strategy_id,
               settlement_status, gross_r, net_r_1x, net_r_2x, mae_r, mfe_r,
               exit_timestamp_utc, settled_at_utc
        FROM cf_expired_signal_settlements
        ORDER BY signal_id ASC
        """
    ).fetchall()

    now_utc = datetime.now(UTC).isoformat()
    inserted = 0
    already_present = 0
    by_outcome: dict[str, int] = {}
    by_eligibility: dict[str, int] = {}
    by_failure: dict[str, int] = {}
    by_direction_stats: dict[str, dict[str, int]] = {}

    for (sid, inst, tf, direction, strat, st_status, gross_r, net_r_1x, net_r_2x, mae_r, mfe_r, exit_ts, settled_ts) in rows:
        sid_s = str(sid)
        dir_s = str(direction).upper()
        outcome, elig, fail_cat, ev_lvl, rationale = classify_forensic_record(st_status, net_r_1x, mae_r, mfe_r)
        snap_status = "ORIGINAL_SNAPSHOT" if sid_s in known_snaps else "SNAPSHOT_UNAVAILABLE"

        by_outcome[outcome] = by_outcome.get(outcome, 0) + 1
        by_eligibility[elig] = by_eligibility.get(elig, 0) + 1
        by_failure[fail_cat] = by_failure.get(fail_cat, 0) + 1
        ds = by_direction_stats.setdefault(dir_s, {"total": 0, "WIN": 0, "LOSS": 0, "BREAK_EVEN": 0, "NOT_TRIGGERED": 0})
        ds["total"] += 1
        if outcome in ds:
            ds[outcome] += 1

        settle_id = "stl-" + hashlib.sha256(f"{sid_s}|{PHASE43_VERSION}".encode("utf-8")).hexdigest()[:14]
        for_id = "for-" + hashlib.sha256(f"{sid_s}|forensic".encode("utf-8")).hexdigest()[:14]

        cur = conn.execute(
            """
            INSERT OR IGNORE INTO p43_settlement_ledger (
                settlement_id, signal_id, evaluation_population, instrument, timeframe,
                direction, strategy_id, original_settlement_status, economic_outcome,
                gross_r, net_r_1x, net_r_2x, mae_r, mfe_r,
                feature_snapshot_status, learning_eligibility, settlement_version,
                outcome_available_utc, settled_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                settle_id, sid_s, evaluation_population, str(inst), str(tf),
                dir_s, str(strat), str(st_status), outcome,
                gross_r, net_r_1x, net_r_2x, mae_r, mfe_r,
                snap_status, elig, PHASE43_VERSION,
                exit_ts or settled_ts, now_utc,
            ),
        )
        if cur.rowcount == 1:
            inserted += 1
        else:
            already_present += 1

        conn.execute(
            """
            INSERT OR IGNORE INTO p43_trade_forensics (
                forensic_id, signal_id, direction, economic_outcome,
                failure_category, evidence_level, rationale, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (for_id, sid_s, dir_s, outcome, fail_cat, ev_lvl, rationale, now_utc),
        )

    conn.commit()
    total_ledger = int(conn.execute("SELECT COUNT(*) FROM p43_settlement_ledger").fetchone()[0])
    return {
        "status": "RECONCILED_OK" if total_ledger >= len(rows) else "PARTIALLY_COMPLETED",
        "total_inspected": len(rows),
        "inserted": inserted,
        "already_present": already_present,
        "total_in_ledger": total_ledger,
        "historical_rows_deleted": 0,
        "fabricated_features_created": 0,
        "by_outcome": dict(sorted(by_outcome.items())),
        "by_eligibility": dict(sorted(by_eligibility.items())),
        "by_failure_category": dict(sorted(by_failure.items())),
        "by_direction": by_direction_stats,
        "safety_lock": dict(SAFETY_LOCK),
    }


def format_moti_phase43_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    tot = stats.get("total_inspected", 0)
    by_o = stats.get("by_outcome", {})
    wins = by_o.get("WIN", 0)
    losses = by_o.get("LOSS", 0)
    not_trig = by_o.get("NOT_TRIGGERED", 0)
    return (
        f"Hi Vishesh! Phase 43 reconciled {tot} expired signal settlements into the immutable settlement "
        f"ledger ({wins} time-exit wins, {losses} time-exit losses, {not_trig} untriggered expired signals) "
        f"with zero deleted losses and zero fabricated feature snapshots. Economic improvement status remains "
        f"NO_VERIFIED_ECONOMIC_IMPROVEMENT, and live trading remains disabled."
    )
