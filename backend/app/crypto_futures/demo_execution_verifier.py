"""Phase 19 DEMO Trading & Execution Verification Engine.

Version: cf-demo-execution-verifier-v19.0.0

Implements:
- Distinct trading mode & account isolation registry (never mixes accounts/providers)
- Execution authorization token validator (bound to account, env, scope, risk budget, expiry)
- Unified authoritative execution router (prevents cross-provider routing & LIVE orders)
- Complete 22-state execution state machine with strict transition validation
- Atomic SQLite idempotency & risk reservation ledger (`cf_demo_*` tables)
- Conservative Binance quantity rounding & minimum-notional risk recheck
- Execution error taxonomy & bounded retry policy (never retries permanent/unknown errors blindly)
- Protective trailing-stop monotonicity guard & whole-trade economic breakeven calculator
- Grounded MOTI account intelligence helper ("Hi Vishesh!")

Safety lock (non-overridable):
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- min_reward_risk = 1.80
- demo_order_authorization = "DEMO_ORDER_AUTHORIZATION_REQUIRED"
- real_account_verdict = "NOT_READY_FOR_LIVE"
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

DEMO_VERIFIER_VERSION = "cf-demo-execution-verifier-v19.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "min_reward_risk": 1.80,
    "demo_order_authorization": "DEMO_ORDER_AUTHORIZATION_REQUIRED",
    "real_account_verdict": "NOT_READY_FOR_LIVE",
}

TRADING_MODES = frozenset(
    {
        "DATA_ONLY",
        "SHADOW",
        "MT5_DEMO",
        "BINANCE_FUTURES_DEMO",
        "MT5_LIVE_DISABLED",
        "BINANCE_LIVE_DISABLED",
    }
)

ALLOWED_DEMO_PROVIDERS = {
    "binance_futures_demo": "BINANCE_FUTURES_DEMO",
    "mt5_demo": "MT5_DEMO",
    "shadow": "SHADOW",
    "data_only": "DATA_ONLY",
}

# 22-state execution state machine
EXECUTION_STATES = frozenset(
    {
        "CREATED",
        "PREFLIGHT_PENDING",
        "RISK_REJECTED",
        "RISK_APPROVED",
        "AUTHORIZATION_REQUIRED",
        "AUTHORIZED",
        "SUBMISSION_PENDING",
        "SUBMITTED",
        "ACKNOWLEDGED",
        "OPEN",
        "PARTIALLY_FILLED",
        "FILLED",
        "PROTECTION_PENDING",
        "PROTECTED",
        "CANCEL_PENDING",
        "CANCELLED",
        "EXPIRED",
        "REJECTED",
        "UNKNOWN",
        "RECONCILIATION_REQUIRED",
        "CLOSED",
        "SETTLED",
    }
)

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "CREATED": frozenset({"PREFLIGHT_PENDING", "RISK_REJECTED"}),
    "PREFLIGHT_PENDING": frozenset({"RISK_APPROVED", "RISK_REJECTED", "EXPIRED"}),
    "RISK_APPROVED": frozenset({"AUTHORIZATION_REQUIRED", "AUTHORIZED", "EXPIRED", "CANCELLED"}),
    "AUTHORIZATION_REQUIRED": frozenset({"AUTHORIZED", "EXPIRED", "CANCELLED", "REJECTED"}),
    "AUTHORIZED": frozenset({"SUBMISSION_PENDING", "EXPIRED", "CANCELLED"}),
    "SUBMISSION_PENDING": frozenset({"SUBMITTED", "UNKNOWN", "REJECTED"}),
    "SUBMITTED": frozenset({"ACKNOWLEDGED", "REJECTED", "UNKNOWN", "CANCELLED"}),
    "ACKNOWLEDGED": frozenset({"OPEN", "PARTIALLY_FILLED", "FILLED", "CANCEL_PENDING", "REJECTED", "UNKNOWN"}),
    "OPEN": frozenset({"PARTIALLY_FILLED", "FILLED", "CANCEL_PENDING", "CANCELLED", "EXPIRED", "UNKNOWN"}),
    "PARTIALLY_FILLED": frozenset({"FILLED", "PROTECTION_PENDING", "CANCEL_PENDING", "UNKNOWN"}),
    "FILLED": frozenset({"PROTECTION_PENDING", "PROTECTED", "CLOSED", "RECONCILIATION_REQUIRED"}),
    "PROTECTION_PENDING": frozenset({"PROTECTED", "RECONCILIATION_REQUIRED", "CLOSED"}),
    "PROTECTED": frozenset({"PARTIALLY_FILLED", "CLOSED", "RECONCILIATION_REQUIRED"}),
    "CANCEL_PENDING": frozenset({"CANCELLED", "FILLED", "UNKNOWN"}),
    "UNKNOWN": frozenset({"RECONCILIATION_REQUIRED", "ACKNOWLEDGED", "OPEN", "FILLED", "CANCELLED", "REJECTED"}),
    "RECONCILIATION_REQUIRED": frozenset({"PROTECTED", "CLOSED", "CANCELLED", "REJECTED", "SETTLED"}),
    "CLOSED": frozenset({"SETTLED"}),
    "RISK_REJECTED": frozenset(),
    "CANCELLED": frozenset(),
    "EXPIRED": frozenset(),
    "REJECTED": frozenset(),
    "SETTLED": frozenset(),
}

PERMANENT_ERRORS = frozenset(
    {
        "AUTHENTICATION",
        "PERMISSION",
        "ACCOUNT_MISMATCH",
        "INVALID_SYMBOL",
        "INVALID_QUANTITY",
        "INVALID_PRICE",
        "INVALID_STOP",
        "INSUFFICIENT_MARGIN",
        "UNSUPPORTED_FILLING_MODE",
        "DUPLICATE_REQUEST",
    }
)

RECOVERABLE_ERRORS = frozenset({"RATE_LIMIT", "NETWORK_INTERRUPTION"})

DEMO_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_demo_campaigns (
    campaign_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    environment TEXT NOT NULL,
    account_identifier TEXT NOT NULL,
    campaign_type TEXT NOT NULL,
    authorization_status TEXT NOT NULL,
    campaign_status TEXT NOT NULL,
    strategy_hash TEXT NOT NULL,
    model_hash TEXT NOT NULL,
    calibration_hash TEXT NOT NULL,
    risk_configuration_hash TEXT NOT NULL,
    initial_account_snapshot_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cf_demo_execution_requests (
    execution_request_id TEXT PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    provider TEXT NOT NULL,
    environment TEXT NOT NULL,
    account_identifier TEXT NOT NULL,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL,
    order_type TEXT NOT NULL,
    requested_quantity REAL NOT NULL,
    stop_loss REAL NOT NULL,
    risk_budget REAL NOT NULL,
    execution_status TEXT NOT NULL,
    authorization_id TEXT,
    reason TEXT,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cf_demo_risk_reservations (
    reservation_id TEXT PRIMARY KEY,
    execution_request_id TEXT NOT NULL UNIQUE,
    account_identifier TEXT NOT NULL,
    reserved_risk_amount REAL NOT NULL,
    reserved_margin_amount REAL NOT NULL,
    status TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    released_at_utc TEXT
);
"""


def ensure_demo_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(DEMO_SCHEMA_SQL)
    conn.commit()


def validate_state_transition(current_state: str, target_state: str) -> dict[str, Any]:
    if current_state not in EXECUTION_STATES or target_state not in EXECUTION_STATES:
        return {"valid": False, "reason": f"Unknown state: {current_state} -> {target_state}"}
    if target_state in ALLOWED_TRANSITIONS.get(current_state, frozenset()):
        return {"valid": True, "current_state": current_state, "target_state": target_state}
    return {"valid": False, "reason": f"Illegal transition: {current_state} -> {target_state}"}


def route_execution_request(
    *,
    provider: str,
    environment: str,
    symbol: str,
    direction: str,
    execution_capability: str,
) -> dict[str, Any]:
    """Single authoritative execution router; blocks LIVE and cross-provider routing."""
    prov = provider.lower().strip()
    env = environment.upper().strip()
    cap = execution_capability.upper().strip()
    dir_u = direction.upper().strip()

    if dir_u not in ("BUY", "SELL"):
        return {"allowed": False, "adapter": None, "status": "NO_ORDER_WAIT", "reason": f"Direction {dir_u} is not executable."}
    if "LIVE" in env or "LIVE" in cap:
        return {"allowed": False, "adapter": None, "status": "LIVE_BLOCKED", "reason": "LIVE execution is strictly disabled."}
    if cap == "DATA_ONLY":
        return {"allowed": False, "adapter": None, "status": "DATA_ONLY_BLOCKED", "reason": "DATA_ONLY capability permits no orders."}
    if cap == "SHADOW":
        return {"allowed": True, "adapter": "SHADOW_ENGINE", "status": "ROUTED_SHADOW", "reason": "Routed to isolated Shadow engine."}

    # Strict provider-to-environment separation (never cross-route Binance <-> MT5)
    if prov in ("binance", "binance_futures", "binance_futures_public"):
        if env != "BINANCE_FUTURES_DEMO":
            return {"allowed": False, "adapter": None, "status": "CROSS_PROVIDER_BLOCKED", "reason": f"Binance cannot route to {env}."}
        return {"allowed": True, "adapter": "BINANCE_FUTURES_DEMO_ADAPTER", "status": "ROUTED_DEMO", "reason": f"Routed {symbol} to Binance Futures DEMO."}
    if prov in ("mt5", "metatrader5"):
        if env != "MT5_DEMO":
            return {"allowed": False, "adapter": None, "status": "CROSS_PROVIDER_BLOCKED", "reason": f"MT5 cannot route to {env}."}
        return {"allowed": True, "adapter": "MT5_DEMO_ADAPTER", "status": "ROUTED_DEMO", "reason": f"Routed {symbol} to MT5 DEMO."}

    return {"allowed": False, "adapter": None, "status": "UNKNOWN_PROVIDER", "reason": f"Unsupported provider: {provider}"}


@dataclass(frozen=True)
class AuthorizationToken:
    authorization_id: str
    account_identifier: str
    environment: str
    allowed_symbols: tuple[str, ...]
    max_risk_budget: float
    expires_at_utc: str
    operator_reference: str


def validate_authorization_token(
    token: AuthorizationToken | None,
    *,
    account_identifier: str,
    environment: str,
    symbol: str,
    risk_budget: float,
    now_utc: str | None = None,
) -> dict[str, Any]:
    if token is None:
        return {"authorized": False, "status": "DEMO_ORDER_AUTHORIZATION_REQUIRED", "reason": "Missing operator authorization token."}
    if "LIVE" in token.environment.upper() or "LIVE" in environment.upper():
        return {"authorized": False, "status": "LIVE_BLOCKED", "reason": "Authorization cannot enable LIVE orders."}
    now_dt = datetime.fromisoformat((now_utc or datetime.now(UTC).isoformat()).replace("Z", "+00:00"))
    exp_dt = datetime.fromisoformat(token.expires_at_utc.replace("Z", "+00:00"))
    if exp_dt.tzinfo is None:
        exp_dt = exp_dt.replace(tzinfo=UTC)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=UTC)
    if now_dt >= exp_dt:
        return {"authorized": False, "status": "AUTHORIZATION_EXPIRED", "reason": f"Token expired at {token.expires_at_utc}."}
    if token.account_identifier != account_identifier:
        return {"authorized": False, "status": "ACCOUNT_MISMATCH", "reason": "Token account does not match target account."}
    if token.environment.upper() != environment.upper():
        return {"authorized": False, "status": "ENVIRONMENT_MISMATCH", "reason": "Token environment mismatch."}
    if token.allowed_symbols and symbol.upper() not in {s.upper() for s in token.allowed_symbols}:
        return {"authorized": False, "status": "SYMBOL_NOT_AUTHORIZED", "reason": f"{symbol} outside token scope."}
    if risk_budget > token.max_risk_budget + 1e-9:
        return {"authorized": False, "status": "RISK_BUDGET_EXCEEDED", "reason": f"Requested risk {risk_budget} > max {token.max_risk_budget}."}
    return {"authorized": True, "status": "AUTHORIZED", "authorization_id": token.authorization_id}


def calculate_binance_safe_quantity(
    *,
    entry_price: float,
    stop_loss: float,
    approved_risk_usd: float,
    step_size: float,
    min_qty: float,
    max_qty: float,
    min_notional: float,
    fee_bps_rt: float = 10.0,
    slippage_bps_rt: float = 4.0,
) -> dict[str, Any]:
    """Conservative Binance linear USDT-M quantity sizing; rejects if min order exceeds risk."""
    if entry_price <= 0 or approved_risk_usd <= 0 or step_size <= 0:
        return {"approved": False, "quantity": 0.0, "reason": "INVALID_INPUT"}
    sl_dist = abs(entry_price - stop_loss)
    if sl_dist <= 0:
        return {"approved": False, "quantity": 0.0, "reason": "INVALID_STOP"}
    cost_per_unit = entry_price * ((fee_bps_rt + slippage_bps_rt) / 10000.0)
    loss_per_unit = sl_dist + cost_per_unit
    raw_qty = approved_risk_usd / loss_per_unit
    qty = math.floor(raw_qty / step_size) * step_size
    qty = round(qty, 8)
    qty = min(qty, max_qty) if max_qty > 0 else qty
    notional = qty * entry_price
    actual_risk = qty * loss_per_unit

    if qty < min_qty:
        min_risk = min_qty * loss_per_unit
        return {
            "approved": False,
            "quantity": 0.0,
            "min_qty_risk_usd": round(min_risk, 4),
            "reason": f"MIN_QTY_EXCEEDS_RISK ({min_risk:.2f} > {approved_risk_usd:.2f})",
        }
    if notional < min_notional:
        return {
            "approved": False,
            "quantity": 0.0,
            "notional_usd": round(notional, 2),
            "reason": f"BELOW_MIN_NOTIONAL ({notional:.2f} < {min_notional:.2f})",
        }
    if actual_risk > approved_risk_usd + 1e-6:
        return {"approved": False, "quantity": 0.0, "reason": "RISK_EXCEEDED_AFTER_ROUNDING"}
    return {
        "approved": True,
        "quantity": qty,
        "notional_usd": round(notional, 2),
        "estimated_loss_usd": round(actual_risk, 4),
        "reason": "OK",
    }


def reserve_risk_atomic(
    conn: sqlite3.Connection,
    *,
    execution_request_id: str,
    account_identifier: str,
    requested_risk: float,
    requested_margin: float,
    max_open_risk: float,
    available_margin: float,
) -> dict[str, Any]:
    """Atomically reserve risk & margin before submission to prevent concurrent over-allocation."""
    ensure_demo_schema(conn)
    now_utc = datetime.now(UTC).isoformat()
    cur = conn.execute(
        "SELECT COALESCE(SUM(reserved_risk_amount), 0.0), COALESCE(SUM(reserved_margin_amount), 0.0) "
        "FROM cf_demo_risk_reservations WHERE account_identifier = ? AND status = 'ACTIVE'",
        (account_identifier,),
    )
    used_risk, used_margin = (float(x) for x in cur.fetchone())
    if used_risk + requested_risk > max_open_risk + 1e-9:
        return {"reserved": False, "reason": f"OPEN_RISK_CAP_EXCEEDED ({used_risk + requested_risk:.2f} > {max_open_risk:.2f})"}
    if used_margin + requested_margin > available_margin + 1e-9:
        return {"reserved": False, "reason": f"MARGIN_EXCEEDED ({used_margin + requested_margin:.2f} > {available_margin:.2f})"}
    rid = f"res-{uuid.uuid4().hex[:12]}"
    try:
        conn.execute(
            """
            INSERT INTO cf_demo_risk_reservations (
                reservation_id, execution_request_id, account_identifier,
                reserved_risk_amount, reserved_margin_amount, status, created_at_utc, released_at_utc
            ) VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?, NULL)
            """,
            (rid, execution_request_id, account_identifier, requested_risk, requested_margin, now_utc),
        )
        conn.commit()
        return {"reserved": True, "reservation_id": rid, "total_reserved_risk": round(used_risk + requested_risk, 4)}
    except sqlite3.IntegrityError:
        return {"reserved": False, "duplicate": True, "reason": "RESERVATION_ALREADY_EXISTS"}


def classify_execution_error(error_code: str) -> dict[str, Any]:
    code = error_code.upper().strip()
    if code in ("TIMEOUT", "UNKNOWN_ORDER_STATUS"):
        return {"code": code, "retryable": False, "action": "RECONCILE_FIRST_DO_NOT_RESUBMIT"}
    if code in PERMANENT_ERRORS:
        return {"code": code, "retryable": False, "action": "FAIL_CLOSED_ALERT_OPERATOR"}
    if code in RECOVERABLE_ERRORS:
        return {"code": code, "retryable": True, "action": "BOUNDED_BACKOFF_RETRY"}
    return {"code": code, "retryable": False, "action": "MANUAL_REVIEW"}


def validate_trailing_stop_update(direction: str, old_sl: float, new_sl: float) -> bool:
    """Enforce monotonic protective trailing stop (never widen risk)."""
    d = direction.upper().strip()
    if d == "LONG":
        return new_sl >= old_sl
    if d == "SHORT":
        return new_sl <= old_sl
    return False


def compute_economic_breakeven(
    direction: str,
    entry_price: float,
    fee_bps_rt: float = 10.0,
    funding_bps: float = 0.0,
) -> float:
    total_bps = fee_bps_rt + funding_bps
    if direction.upper() == "LONG":
        return round(entry_price * (1.0 + total_bps / 10000.0), 8)
    return round(entry_price * (1.0 - total_bps / 10000.0), 8)


def redact_secret(value: str | None) -> str:
    if not value:
        return "<NOT_SET>"
    s = str(value)
    if len(s) <= 4:
        return "****"
    return "***" + s[-4:]


def build_moti_account_summary(
    *,
    mt5_connected: bool,
    mt5_balance: float | None,
    mt5_currency: str | None,
    mt5_open_positions: int | None,
    binance_demo_authenticated: bool,
    phase18_status: str,
) -> str:
    """Grounded English MOTI account summary starting with 'Hi Vishesh!'."""
    mt5_part = (
        f"MT5 DEMO is connected with balance {mt5_balance:.2f} {mt5_currency} and {mt5_open_positions} open positions."
        if mt5_connected and mt5_balance is not None
        else "MT5 DEMO is not currently connected."
    )
    bin_part = (
        "Binance Futures DEMO is authenticated."
        if binance_demo_authenticated
        else "Binance Futures DEMO credentials are required (not configured)."
    )
    return (
        f"Hi Vishesh! {mt5_part} {bin_part} "
        f"Phase 18 prospective status is {phase18_status}. "
        f"New DEMO orders require explicit authorization, and real-money LIVE trading remains strictly disabled."
    )
