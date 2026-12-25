"""Phase 24 Intelligent Capital Protection Engine.

Version: cf-capital-protection-v24.0.0

Implements:
- All 16 persistent capital protection states with strictest-wins evaluation
- Cash-flow-adjusted equity & drawdown accounting (deposits/withdrawals excluded)
- Consecutive economically-settled loss intelligence (excludes breakeven/untriggered)
- Market stress detection & liquidation distance safety gate
- Strategy suspension lifecycle (`ACTIVE_RESEARCH` -> `SUSPENDED` / `REJECTED`)
- Persistent emergency kill switch (survives restarts; never silently clears)
- Non-destructive SQLite tables (`cf_protection_*`, `cf_kill_switch_state`)
- Grounded MOTI protection summary ("Hi Vishesh!")

Safety lock (non-overridable):
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = "DATA_ONLY"
- min_reward_risk = 1.80
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime
from typing import Any

PROTECTION_VERSION = "cf-capital-protection-v24.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
}

# Ordered from least restrictive to strictest
STATE_SEVERITY: dict[str, int] = {
    "NORMAL": 0,
    "CAUTION": 10,
    "REDUCED_RISK": 20,
    "COOLDOWN": 30,
    "DAILY_PROFIT_LOCK": 40,
    "DAILY_LOSS_LOCK": 50,
    "WEEKLY_LOSS_LOCK": 60,
    "MONTHLY_LOSS_LOCK": 70,
    "DRAWDOWN_LOCK": 80,
    "MARKET_STRESS_LOCK": 85,
    "LIQUIDATION_RISK_LOCK": 90,
    "DATA_UNAVAILABLE": 92,
    "BROKER_DISCONNECTED": 94,
    "RECONCILIATION_REQUIRED": 96,
    "MANUAL_STOP": 98,
    "EMERGENCY_STOP": 100,
}

PROTECTION_STATES = frozenset(STATE_SEVERITY.keys())

STRATEGY_STATUSES = frozenset(
    {
        "ACTIVE_RESEARCH",
        "ACTIVE_SHADOW",
        "CAUTION",
        "SUSPENDED",
        "REVALIDATION_REQUIRED",
        "REJECTED",
    }
)

PROTECTION_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_protection_events (
    event_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    previous_state TEXT NOT NULL,
    new_state TEXT NOT NULL,
    trigger_reason TEXT NOT NULL,
    risk_snapshot_json TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    recovery_conditions TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cf_pe24_acc ON cf_protection_events(account_id, created_at_utc);

CREATE TABLE IF NOT EXISTS cf_protection_locks (
    lock_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    lock_state TEXT NOT NULL,
    period_scope TEXT NOT NULL,
    trigger_reason TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at_utc TEXT NOT NULL,
    cleared_at_utc TEXT
);
CREATE INDEX IF NOT EXISTS idx_cf_pl24_acc ON cf_protection_locks(account_id, active);

CREATE TABLE IF NOT EXISTS cf_kill_switch_state (
    switch_id TEXT PRIMARY KEY,
    active INTEGER NOT NULL,
    reason TEXT,
    activated_at_utc TEXT,
    updated_at_utc TEXT NOT NULL
);
"""


def ensure_protection_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(PROTECTION_SCHEMA_SQL)
    conn.commit()


def adjust_equity_for_cashflows(
    *,
    starting_equity: float,
    current_equity: float,
    deposits: float = 0.0,
    withdrawals: float = 0.0,
) -> dict[str, Any]:
    """Exclude external deposits/withdrawals from trading P&L and return %."""
    net_cashflow = float(deposits) - float(withdrawals)
    adjusted_pnl = (float(current_equity) - float(starting_equity)) - net_cashflow
    base = float(starting_equity) + max(0.0, net_cashflow)
    return_pct = (adjusted_pnl / base * 100.0) if base > 0 else 0.0
    return {
        "starting_equity": round(float(starting_equity), 4),
        "current_equity": round(float(current_equity), 4),
        "net_external_cashflow": round(net_cashflow, 4),
        "trading_pnl": round(adjusted_pnl, 4),
        "trading_return_pct": round(return_pct, 4),
    }


def compute_drawdown_tier(drawdown_pct: float) -> dict[str, Any]:
    """5-tier capital protection drawdown schedule (never increases risk)."""
    dd = max(0.0, float(drawdown_pct))
    if dd >= 20.0:
        return {"tier": 5, "state": "DRAWDOWN_LOCK", "risk_multiplier": 0.0, "new_entries_allowed": False, "note": "Independent review required"}
    if dd >= 12.0:
        return {"tier": 4, "state": "DRAWDOWN_LOCK", "risk_multiplier": 0.0, "new_entries_allowed": False, "note": "New entries blocked"}
    if dd >= 7.0:
        return {"tier": 3, "state": "REDUCED_RISK", "risk_multiplier": 0.25, "new_entries_allowed": True, "note": "Risk reduced to 25%"}
    if dd >= 4.0:
        return {"tier": 2, "state": "CAUTION", "risk_multiplier": 0.50, "new_entries_allowed": True, "note": "Caution: risk halved"}
    return {"tier": 1, "state": "NORMAL", "risk_multiplier": 1.0, "new_entries_allowed": True, "note": "Normal operation"}


def count_consecutive_losses(outcomes: list[str]) -> int:
    """Count trailing economically-settled LOSS outcomes.

    Ignores UNTRIGGERED, EXPIRED, UNRESOLVED, and resets streak on WIN;
    BREAKEVEN leaves the streak neutral (neither increments nor resets).
    """
    streak = 0
    for raw in reversed(outcomes):
        o = str(raw).upper().strip()
        if o in ("UNTRIGGERED", "EXPIRED", "UNRESOLVED", "TECHNICAL_FAILURE"):
            continue
        if o in ("LOSS", "LOSS_SL"):
            streak += 1
        elif o in ("WIN", "WIN_TP1", "WIN_TP2", "WIN_TP3"):
            break
        # BREAKEVEN is neutral
    return streak


def assess_market_stress(
    *,
    realized_vol_ratio: float = 1.0,
    spread_bps: float = 2.0,
    btc_1h_change_pct: float = 0.0,
    funding_rate_abs_bps: float = 1.0,
    data_stale: bool = False,
) -> dict[str, Any]:
    reasons: list[str] = []
    if data_stale:
        reasons.append("DATA_UNAVAILABLE")
    if realized_vol_ratio >= 3.0:
        reasons.append(f"VOLATILITY_SHOCK_{realized_vol_ratio:.2f}x")
    if spread_bps >= 25.0:
        reasons.append(f"SPREAD_EXPANSION_{spread_bps:.1f}bps")
    if abs(btc_1h_change_pct) >= 5.0:
        reasons.append(f"BTC_SHOCK_{btc_1h_change_pct:+.2f}%")
    if funding_rate_abs_bps >= 15.0:
        reasons.append(f"FUNDING_ANOMALY_{funding_rate_abs_bps:.1f}bps")

    if data_stale:
        level = "DATA_UNAVAILABLE"
    elif len(reasons) >= 2 or abs(btc_1h_change_pct) >= 7.0 or realized_vol_ratio >= 4.0:
        level = "MARKET_STRESS_LOCK"
    elif reasons:
        level = "CAUTION"
    else:
        level = "NORMAL"
    return {"state": level, "stressed": level != "NORMAL", "reasons": reasons}


def check_liquidation_safety(
    *,
    direction: str,
    entry_price: float,
    stop_loss: float,
    liquidation_price: float | None,
    min_buffer_ratio: float = 1.5,
) -> dict[str, Any]:
    """Reject if liquidation price is missing or SL lacks safety buffer before liquidation."""
    if liquidation_price is None or liquidation_price <= 0:
        return {"safe": False, "state": "LIQUIDATION_RISK_LOCK", "reason": "MISSING_LIQUIDATION_PRICE"}
    sl_dist = abs(entry_price - stop_loss)
    liq_dist = abs(entry_price - liquidation_price)
    if sl_dist <= 0:
        return {"safe": False, "state": "LIQUIDATION_RISK_LOCK", "reason": "INVALID_STOP_DISTANCE"}
    if direction.upper() in ("LONG", "BUY") and liquidation_price >= stop_loss:
        return {"safe": False, "state": "LIQUIDATION_RISK_LOCK", "reason": "LIQUIDATION_INSIDE_LONG_SL"}
    if direction.upper() in ("SHORT", "SELL") and liquidation_price <= stop_loss:
        return {"safe": False, "state": "LIQUIDATION_RISK_LOCK", "reason": "LIQUIDATION_INSIDE_SHORT_SL"}
    ratio = liq_dist / sl_dist
    if ratio < min_buffer_ratio:
        return {"safe": False, "state": "LIQUIDATION_RISK_LOCK", "buffer_ratio": round(ratio, 3), "reason": f"INSUFFICIENT_LIQ_BUFFER_{ratio:.2f}x"}
    return {"safe": True, "state": "NORMAL", "buffer_ratio": round(ratio, 3), "reason": "OK"}


def evaluate_protection_state(
    *,
    active_states: list[str],
    daily_loss_pct: float = 0.0,
    daily_loss_limit_pct: float = 2.0,
    daily_realized_profit_pct: float = 0.0,
    daily_profit_target_pct: float | None = None,
    weekly_loss_pct: float = 0.0,
    weekly_loss_limit_pct: float = 5.0,
    monthly_loss_pct: float = 0.0,
    monthly_loss_limit_pct: float = 10.0,
    drawdown_pct: float = 0.0,
    kill_switch_active: bool = False,
    broker_disconnected: bool = False,
    reconciliation_required: bool = False,
    market_stressed: bool = False,
    data_unavailable: bool = False,
) -> dict[str, Any]:
    """Combine all active restrictions and enforce the strictest prevailing state."""
    triggered: set[str] = {s.upper() for s in active_states if s.upper() in PROTECTION_STATES}
    if kill_switch_active:
        triggered.add("EMERGENCY_STOP")
    if reconciliation_required:
        triggered.add("RECONCILIATION_REQUIRED")
    if broker_disconnected:
        triggered.add("BROKER_DISCONNECTED")
    if data_unavailable:
        triggered.add("DATA_UNAVAILABLE")
    if market_stressed:
        triggered.add("MARKET_STRESS_LOCK")
    if monthly_loss_pct >= monthly_loss_limit_pct:
        triggered.add("MONTHLY_LOSS_LOCK")
    if weekly_loss_pct >= weekly_loss_limit_pct:
        triggered.add("WEEKLY_LOSS_LOCK")
    if daily_loss_pct >= daily_loss_limit_pct:
        triggered.add("DAILY_LOSS_LOCK")
    if daily_profit_target_pct is not None and daily_realized_profit_pct >= daily_profit_target_pct:
        triggered.add("DAILY_PROFIT_LOCK")
    dd_tier = compute_drawdown_tier(drawdown_pct)
    if dd_tier["state"] != "NORMAL":
        triggered.add(dd_tier["state"])

    if not triggered:
        prevailing = "NORMAL"
    else:
        prevailing = max(triggered, key=lambda s: STATE_SEVERITY.get(s, 0))

    new_entries_allowed = STATE_SEVERITY[prevailing] < STATE_SEVERITY["COOLDOWN"]
    return {
        "prevailing_state": prevailing,
        "severity": STATE_SEVERITY[prevailing],
        "active_restrictions": sorted(triggered, key=lambda s: STATE_SEVERITY.get(s, 0), reverse=True),
        "new_entries_allowed": new_entries_allowed,
        "risk_multiplier": 0.0 if not new_entries_allowed else dd_tier["risk_multiplier"],
        "protective_monitoring_active": True,
        "execution_allowed": False,
    }


def persist_lock(
    conn: sqlite3.Connection,
    *,
    account_id: str,
    lock_state: str,
    period_scope: str,
    trigger_reason: str,
) -> dict[str, Any]:
    ensure_protection_schema(conn)
    now_utc = datetime.now(UTC).isoformat()
    lid = f"lock-{uuid.uuid4().hex[:10]}"
    conn.execute(
        """
        INSERT INTO cf_protection_locks (lock_id, account_id, lock_state, period_scope, trigger_reason, active, created_at_utc, cleared_at_utc)
        VALUES (?, ?, ?, ?, ?, 1, ?, NULL)
        """,
        (lid, account_id, lock_state, period_scope, trigger_reason, now_utc),
    )
    conn.commit()
    return {"lock_id": lid, "account_id": account_id, "lock_state": lock_state, "period_scope": period_scope, "active": True}


def reset_daily_locks_preserve_higher(conn: sqlite3.Connection, account_id: str) -> int:
    """Clear only DAILY locks on timezone rollover; NEVER clear WEEKLY/MONTHLY/DRAWDOWN/EMERGENCY locks."""
    ensure_protection_schema(conn)
    now_utc = datetime.now(UTC).isoformat()
    cur = conn.execute(
        "UPDATE cf_protection_locks SET active = 0, cleared_at_utc = ? "
        "WHERE account_id = ? AND period_scope = 'DAILY' AND active = 1",
        (now_utc, account_id),
    )
    conn.commit()
    return int(cur.rowcount or 0)


def activate_kill_switch(conn: sqlite3.Connection, reason: str) -> dict[str, Any]:
    ensure_protection_schema(conn)
    now_utc = datetime.now(UTC).isoformat()
    conn.execute(
        """
        INSERT INTO cf_kill_switch_state (switch_id, active, reason, activated_at_utc, updated_at_utc)
        VALUES ('GLOBAL', 1, ?, ?, ?)
        ON CONFLICT(switch_id) DO UPDATE SET active=1, reason=excluded.reason, activated_at_utc=excluded.activated_at_utc, updated_at_utc=excluded.updated_at_utc
        """,
        (reason, now_utc, now_utc),
    )
    conn.commit()
    return {"switch_id": "GLOBAL", "active": True, "reason": reason, "activated_at_utc": now_utc}


def get_kill_switch_state(conn: sqlite3.Connection) -> dict[str, Any]:
    ensure_protection_schema(conn)
    row = conn.execute("SELECT active, reason, activated_at_utc, updated_at_utc FROM cf_kill_switch_state WHERE switch_id = 'GLOBAL'").fetchone()
    if not row:
        return {"switch_id": "GLOBAL", "active": False, "reason": None, "activated_at_utc": None}
    return {"switch_id": "GLOBAL", "active": bool(row[0]), "reason": row[1], "activated_at_utc": row[2], "updated_at_utc": row[3]}


def classify_strategy_health(
    *,
    resolved_trades: int,
    expectancy_r: float | None,
    profit_factor: float | None,
    cost_2x_expectancy_r: float | None,
    min_trades: int = 30,
) -> str:
    if resolved_trades < min_trades or expectancy_r is None:
        return "ACTIVE_RESEARCH"
    if expectancy_r <= 0.0 and (profit_factor is None or profit_factor < 1.0):
        return "SUSPENDED"
    if cost_2x_expectancy_r is not None and cost_2x_expectancy_r <= 0.0:
        return "CAUTION"
    return "ACTIVE_SHADOW"


def build_moti_protection_summary(
    *,
    prevailing_state: str,
    kill_switch_active: bool,
    drawdown_pct: float,
    consecutive_losses: int,
    resolved_trades: int,
    win_rate_pct: float | None,
) -> str:
    ks = "ACTIVE" if kill_switch_active else "OFF"
    return (
        f"Hi Vishesh! Capital protection status is {prevailing_state} (kill switch: {ks}). "
        f"Current drawdown is {drawdown_pct:.2f}% with {consecutive_losses} consecutive losses. "
        f"Verified exploratory shadow win rate is {win_rate_pct}% across {resolved_trades} resolved trades — "
        f"60%, 70%, and 80% targets are not yet achieved. Real-money execution remains disabled."
    )
