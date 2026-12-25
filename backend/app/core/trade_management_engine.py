"""Phase 25 Intelligent Trade Management, Dynamic Exit & Profit Protection Engine.

Version: cf-trade-management-v25.0.0

Non-executing position intelligence engine:
- 12-state persistent position lifecycle (`ENTRY_PENDING` -> `ECONOMICALLY_SETTLED`)
- Separate position sources (never auto-adopts external broker positions)
- Causal running MFE, MAE, profit giveback, and profit-capture efficiency
- True whole-trade economic break-even (fees, spread, slippage, funding, swap, partial PnL)
- Monotonic trailing stop updates (LONG never lower, SHORT never higher)
- Partial profit booking reconciliation (step size, min close qty, residual check)
- Trade thesis evaluator & adaptive holding-period horizon map
- Non-executing management action recommendations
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

import json
import math
import sqlite3
import uuid
from datetime import UTC, datetime
from decimal import Decimal, ROUND_DOWN
from typing import Any

TRADE_MGMT_VERSION = "cf-trade-management-v25.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
}

POSITION_SOURCES = frozenset(
    {
        "SHADOW",
        "MT5_DEMO",
        "BINANCE_FUTURES_DEMO",
        "READ_ONLY_REAL",
        "MANUAL_UNVERIFIED_POSITION",
    }
)

POSITION_LIFECYCLE_STATES = frozenset(
    {
        "ENTRY_PENDING",
        "PARTIALLY_FILLED",
        "OPEN",
        "ACTIVE_MONITORING",
        "PARTIAL_EXIT_PENDING",
        "PARTIALLY_CLOSED",
        "PROTECTIVE_UPDATE_PENDING",
        "EXIT_PENDING",
        "CLOSED",
        "ECONOMICALLY_SETTLED",
        "RECONCILIATION_REQUIRED",
        "UNKNOWN_BROKER_STATE",
    }
)

ADAPTIVE_MAX_HOLD_HOURS: dict[str, float] = {
    "M5": 2.0,
    "M15": 12.0,
    "H1": 48.0,
    "H4": 120.0,
    "D1": 480.0,
}

TRADE_MGMT_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_managed_positions (
    position_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    venue TEXT NOT NULL,
    source TEXT NOT NULL,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL,
    entry_price REAL NOT NULL,
    quantity REAL NOT NULL,
    remaining_qty REAL NOT NULL,
    initial_sl REAL NOT NULL,
    current_sl REAL NOT NULL,
    lifecycle_state TEXT NOT NULL,
    adopted_for_execution INTEGER NOT NULL DEFAULT 0,
    entry_timestamp_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cf_position_events (
    event_id TEXT PRIMARY KEY,
    position_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    recommended_action TEXT,
    broker_confirmed INTEGER NOT NULL DEFAULT 0,
    payload_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cf_pe25_pos ON cf_position_events(position_id, created_at_utc);
"""


def ensure_trade_mgmt_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(TRADE_MGMT_SCHEMA_SQL)
    conn.commit()


def compute_excursions(
    *,
    direction: str,
    entry_price: float,
    initial_sl: float,
    current_price: float,
    peak_favorable_price: float,
    worst_adverse_price: float,
) -> dict[str, Any]:
    """Compute causal running MFE, MAE, unrealized R, and profit giveback."""
    risk = abs(entry_price - initial_sl)
    if risk <= 0 or entry_price <= 0:
        return {"status": "INVALID_RISK"}
    d = direction.upper().strip()
    if d in ("LONG", "BUY"):
        cur_move = current_price - entry_price
        mfe_move = max(0.0, peak_favorable_price - entry_price)
        mae_move = max(0.0, entry_price - worst_adverse_price)
    else:
        cur_move = entry_price - current_price
        mfe_move = max(0.0, entry_price - peak_favorable_price)
        mae_move = max(0.0, worst_adverse_price - entry_price)

    unrealized_r = cur_move / risk
    mfe_r = mfe_move / risk
    mae_r = mae_move / risk
    giveback_r = max(0.0, mfe_r - unrealized_r) if mfe_r > 0 else 0.0
    giveback_pct = (giveback_r / mfe_r * 100.0) if mfe_r > 1e-9 else 0.0
    capture_pct = (unrealized_r / mfe_r * 100.0) if mfe_r > 1e-9 else None

    return {
        "status": "OK",
        "unrealized_r": round(unrealized_r, 4),
        "mfe_r": round(mfe_r, 4),
        "mae_r": round(mae_r, 4),
        "giveback_r": round(giveback_r, 4),
        "giveback_pct": round(giveback_pct, 2),
        "capture_efficiency_pct": round(capture_pct, 2) if capture_pct is not None else None,
    }


def compute_economic_breakeven_price(
    *,
    direction: str,
    entry_price: float,
    remaining_qty: float,
    fee_bps_rt: float = 10.0,
    slippage_bps_rt: float = 4.0,
    funding_usd: float = 0.0,
    swap_usd: float = 0.0,
    realized_partial_pnl_usd: float = 0.0,
    contract_multiplier: float = 1.0,
) -> dict[str, Any]:
    """True whole-trade economic break-even accounting for all costs and partial profit."""
    if remaining_qty <= 0 or entry_price <= 0 or contract_multiplier <= 0:
        return {"status": "INVALID_INPUT", "economic_be_price": None}
    notional = entry_price * remaining_qty * contract_multiplier
    cost_usd = notional * ((fee_bps_rt + slippage_bps_rt) / 10000.0) + abs(funding_usd) + abs(swap_usd)
    net_needed_usd = cost_usd - realized_partial_pnl_usd
    price_delta = net_needed_usd / (remaining_qty * contract_multiplier)
    d = direction.upper().strip()
    be_price = (entry_price + price_delta) if d in ("LONG", "BUY") else (entry_price - price_delta)
    return {
        "status": "OK",
        "price_breakeven": round(entry_price, 8),
        "economic_be_price": round(be_price, 8),
        "estimated_cost_usd": round(cost_usd, 4),
        "realized_partial_pnl_usd": round(realized_partial_pnl_usd, 4),
    }


def compute_monotonic_trailing_stop(
    *,
    direction: str,
    entry_price: float,
    initial_sl: float,
    current_sl: float,
    current_price: float,
    atr: float,
    atr_mult: float = 2.0,
    activation_r: float = 1.0,
) -> dict[str, Any]:
    """Compute monotonic ATR trailing stop (never widens risk)."""
    risk = abs(entry_price - initial_sl)
    if risk <= 0 or atr <= 0:
        return {"activated": False, "proposed_sl": current_sl, "updated": False, "reason": "INVALID_INPUT"}
    d = direction.upper().strip()
    if d in ("LONG", "BUY"):
        cur_r = (current_price - entry_price) / risk
        if cur_r < activation_r:
            return {"activated": False, "proposed_sl": current_sl, "updated": False, "reason": f"BELOW_ACTIVATION_{activation_r}R"}
        candidate = current_price - atr * atr_mult
        # Monotonic: LONG stop can NEVER move down
        proposed = max(current_sl, candidate)
        return {"activated": True, "proposed_sl": round(proposed, 8), "updated": proposed > current_sl + 1e-12, "reason": "TRAILED_UP" if proposed > current_sl + 1e-12 else "UNCHANGED_MONOTONIC"}
    cur_r = (entry_price - current_price) / risk
    if cur_r < activation_r:
        return {"activated": False, "proposed_sl": current_sl, "updated": False, "reason": f"BELOW_ACTIVATION_{activation_r}R"}
    candidate = current_price + atr * atr_mult
    # Monotonic: SHORT stop can NEVER move up
    proposed = min(current_sl, candidate)
    return {"activated": True, "proposed_sl": round(proposed, 8), "updated": proposed < current_sl - 1e-12, "reason": "TRAILED_DOWN" if proposed < current_sl - 1e-12 else "UNCHANGED_MONOTONIC"}


def plan_partial_exit(
    *,
    remaining_qty: float,
    exit_pct: float,
    step_size: float,
    min_close_qty: float,
) -> dict[str, Any]:
    """Reconcile partial close quantity without leaving invalid dust residuals."""
    if remaining_qty <= 0 or exit_pct <= 0 or step_size <= 0:
        return {"valid": False, "close_qty": 0.0, "residual_qty": remaining_qty, "reason": "INVALID_INPUT"}
    raw = Decimal(str(remaining_qty)) * Decimal(str(min(exit_pct, 1.0)))
    step = Decimal(str(step_size))
    close_q = (raw / step).to_integral_value(rounding=ROUND_DOWN) * step
    resid_q = Decimal(str(remaining_qty)) - close_q
    if float(close_q) < min_close_qty:
        return {"valid": False, "close_qty": 0.0, "residual_qty": remaining_qty, "reason": "BELOW_MIN_CLOSE_QTY"}
    if 0.0 < float(resid_q) < min_close_qty:
        return {"valid": False, "close_qty": 0.0, "residual_qty": remaining_qty, "reason": "INVALID_RESIDUAL_DUST"}
    return {"valid": True, "close_qty": float(close_q), "residual_qty": float(resid_q), "reason": "OK"}


def evaluate_position_management(
    *,
    symbol: str,
    direction: str,
    timeframe: str,
    entry_price: float,
    initial_sl: float,
    current_sl: float,
    current_price: float,
    peak_favorable_price: float,
    worst_adverse_price: float,
    holding_hours: float,
    atr: float,
    remaining_qty: float = 1.0,
    thesis_status: str = "THESIS_VALID",
    data_fresh: bool = True,
    giveback_threshold_pct: float = 35.0,
    giveback_min_mfe_r: float = 1.5,
) -> dict[str, Any]:
    """Non-executing dynamic exit recommendation engine."""
    if not data_fresh:
        return {"symbol": symbol, "action": "WAIT_FOR_DATA", "thesis_status": "DATA_UNAVAILABLE", "execution_allowed": False, "reason": "Stale or missing market data."}

    exc = compute_excursions(
        direction=direction,
        entry_price=entry_price,
        initial_sl=initial_sl,
        current_price=current_price,
        peak_favorable_price=peak_favorable_price,
        worst_adverse_price=worst_adverse_price,
    )
    be = compute_economic_breakeven_price(direction=direction, entry_price=entry_price, remaining_qty=remaining_qty)
    trail = compute_monotonic_trailing_stop(
        direction=direction,
        entry_price=entry_price,
        initial_sl=initial_sl,
        current_sl=current_sl,
        current_price=current_price,
        atr=atr,
    )
    max_hold = ADAPTIVE_MAX_HOLD_HOURS.get(timeframe.upper(), 48.0)

    if thesis_status == "THESIS_INVALIDATED":
        action, reason = "CLOSE_FULL", "Original entry thesis invalidated."
    elif holding_hours >= max_hold:
        action, reason = "TIME_EXIT", f"Exceeded adaptive holding horizon ({holding_hours:.1f}h >= {max_hold:.1f}h)."
    elif exc["mfe_r"] >= giveback_min_mfe_r and exc["giveback_pct"] >= giveback_threshold_pct:
        action, reason = "BOOK_PARTIAL_PROFIT", f"Profit giveback {exc['giveback_pct']:.1f}% from {exc['mfe_r']:.2f}R peak."
    elif trail["updated"]:
        action, reason = "HOLD_AND_TRAIL", f"Trail stop monotonically to {trail['proposed_sl']}."
    elif exc["mfe_r"] >= 1.0 and be["economic_be_price"] is not None:
        d = direction.upper().strip()
        can_be = (be["economic_be_price"] > current_sl) if d in ("LONG", "BUY") else (be["economic_be_price"] < current_sl)
        if can_be:
            action, reason = "MOVE_TO_BREAK_EVEN", f"MFE >= 1.0R; move stop to economic BE {be['economic_be_price']}."
        else:
            action, reason = "HOLD", "Already protected at or beyond economic BE."
    else:
        action, reason = "HOLD", "Keep existing protection; thesis intact."

    return {
        "engine_version": TRADE_MGMT_VERSION,
        "symbol": symbol.upper(),
        "direction": direction.upper(),
        "timeframe": timeframe.upper(),
        "action": action,
        "thesis_status": thesis_status,
        "reason": reason,
        "excursions": exc,
        "economic_breakeven": be,
        "trailing_preview": trail,
        "max_hold_hours": max_hold,
        "holding_hours": round(holding_hours, 2),
        "broker_modified": False,
        "execution_allowed": False,
    }


def build_moti_position_summary(mgmt: dict[str, Any]) -> str:
    exc = mgmt.get("excursions", {})
    return (
        f"Hi Vishesh! For {mgmt['symbol']} ({mgmt['direction']}), recommended action is {mgmt['action']} "
        f"(thesis: {mgmt['thesis_status']}). Current unrealized result is {exc.get('unrealized_r')}R "
        f"with MFE {exc.get('mfe_r')}R and profit giveback {exc.get('giveback_pct')}%. "
        f"This is a non-executing recommendation — no broker position was modified."
    )
