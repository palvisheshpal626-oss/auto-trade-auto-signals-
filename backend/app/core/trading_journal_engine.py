"""Phase 36: Professional Trading Journal Engine (non-executing).

Implements environment-separated accounts, manual real-account trade recording
without API credentials, precision-safe Decimal linear P&L and partial-exit accounting,
cash-flow-separated balance reconciliation, R-multiple calculation, append-only
correction audit trail, CSV formula-injection protection, mistake classification,
manual-trade learning governance, and grounded MOTI summaries.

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

import json
import sqlite3
import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

TRADING_JOURNAL_VERSION = "cf-trading-journal-v36.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

JOURNAL_ENVIRONMENTS: frozenset[str] = frozenset({
    "MT5_DEMO",
    "BINANCE_DEMO",
    "MANUAL_REAL_ACCOUNT",
    "BROKER_REAL_READ_ONLY",
    "SHADOW",
    "PAPER_TRADING",
    "HISTORICAL_BACKTEST",
    "MARKET_REPLAY",
})

TRADE_LIFECYCLE_STATES: frozenset[str] = frozenset({
    "PLANNED",
    "WAITING_FOR_ENTRY",
    "ORDER_PENDING",
    "PARTIALLY_FILLED",
    "OPEN",
    "PARTIALLY_CLOSED",
    "CLOSED",
    "CANCELLED",
    "EXPIRED_UNTRIGGERED",
    "RECONCILIATION_REQUIRED",
    "DATA_UNAVAILABLE",
})


def _dec(val: Any, name: str) -> Decimal:
    try:
        d = Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Invalid decimal for {name}: {val!r}") from exc
    if not d.is_finite():
        raise ValueError(f"Non-finite decimal for {name}: {val!r}")
    return d


def ensure_journal_schema(conn: sqlite3.Connection) -> None:
    """Create Phase 36 durable SQLite tables (never drops or alters existing history)."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS p36_journal_accounts (
            account_id TEXT PRIMARY KEY,
            account_name TEXT NOT NULL,
            environment TEXT NOT NULL,
            venue TEXT NOT NULL,
            currency TEXT NOT NULL,
            starting_balance TEXT NOT NULL,
            verification_status TEXT NOT NULL,
            max_risk_per_trade_pct REAL NOT NULL,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS p36_journal_trades (
            trade_id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL,
            environment TEXT NOT NULL,
            venue TEXT NOT NULL,
            instrument TEXT NOT NULL,
            direction TEXT NOT NULL,
            status TEXT NOT NULL,
            entry_price TEXT NOT NULL,
            entry_qty TEXT NOT NULL,
            remaining_qty TEXT NOT NULL,
            avg_exit_price TEXT,
            closed_qty TEXT NOT NULL,
            gross_pnl TEXT,
            total_costs TEXT NOT NULL,
            net_pnl TEXT,
            initial_risk_amount TEXT,
            r_multiple TEXT,
            economic_outcome TEXT NOT NULL,
            learning_eligibility TEXT NOT NULL,
            entry_ts_utc TEXT NOT NULL,
            exit_ts_utc TEXT,
            notes TEXT,
            created_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS p36_journal_cashflows (
            cashflow_id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL,
            flow_type TEXT NOT NULL,
            amount TEXT NOT NULL,
            currency TEXT NOT NULL,
            ts_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS p36_journal_corrections (
            correction_id TEXT PRIMARY KEY,
            trade_id TEXT NOT NULL,
            field_name TEXT NOT NULL,
            old_value TEXT,
            new_value TEXT,
            reason TEXT NOT NULL,
            editor TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );
        """
    )
    conn.commit()


def calculate_linear_pnl(
    direction: str,
    entry_price: Any,
    exit_price: Any,
    qty: Any,
    total_costs: Any = "0",
    contract_multiplier: Any = "1",
) -> dict[str, str]:
    """Precision-safe Decimal linear P&L calculation (fees/funding/swap included in total_costs)."""
    side = direction.upper().strip()
    if side not in {"LONG", "BUY", "SHORT", "SELL"}:
        raise ValueError(f"Invalid direction: {direction!r}")
    sign = Decimal("1") if side in {"LONG", "BUY"} else Decimal("-1")

    ep = _dec(entry_price, "entry_price")
    xp = _dec(exit_price, "exit_price")
    q = _dec(qty, "qty")
    costs = _dec(total_costs, "total_costs")
    mult = _dec(contract_multiplier, "contract_multiplier")
    if ep <= 0 or xp <= 0 or q <= 0 or mult <= 0 or costs < 0:
        raise ValueError("Prices, qty, and multiplier must be > 0; costs must be >= 0")

    gross = sign * (xp - ep) * q * mult
    net = gross - costs
    return {
        "gross_pnl": str(gross.quantize(Decimal("0.0001"))),
        "total_costs": str(costs.quantize(Decimal("0.0001"))),
        "net_pnl": str(net.quantize(Decimal("0.0001"))),
    }


def calculate_r_multiple(net_pnl: Any, initial_risk: Any) -> str | None:
    """Compute Net R = net_pnl / initial_risk using Decimal; None when unavailable or zero."""
    if initial_risk is None:
        return None
    r = _dec(initial_risk, "initial_risk")
    if r <= 0:
        return None
    n = _dec(net_pnl, "net_pnl")
    return str((n / r).quantize(Decimal("0.0001")))


def classify_economic_outcome(net_pnl: Any, tolerance: str = "0.01") -> str:
    n = _dec(net_pnl, "net_pnl")
    tol = _dec(tolerance, "tolerance")
    if n > tol:
        return "WIN"
    if n < -tol:
        return "LOSS"
    return "BREAK_EVEN"


def reconcile_account_balance(
    starting_balance: Any,
    deposits: Any,
    withdrawals: Any,
    realized_net_trading_pnl: Any,
    reported_ending_balance: Any | None = None,
) -> dict[str, Any]:
    """Reconcile ending balance while keeping deposits/withdrawals separate from trading P&L."""
    sb = _dec(starting_balance, "starting_balance")
    dep = _dec(deposits, "deposits")
    wd = _dec(withdrawals, "withdrawals")
    pnl = _dec(realized_net_trading_pnl, "realized_net_trading_pnl")
    expected = sb + dep - wd + pnl
    diff = None
    if reported_ending_balance is not None:
        rep = _dec(reported_ending_balance, "reported_ending_balance")
        diff = str((rep - expected).quantize(Decimal("0.0001")))
    return {
        "starting_balance": str(sb.quantize(Decimal("0.0001"))),
        "deposits": str(dep.quantize(Decimal("0.0001"))),
        "withdrawals": str(wd.quantize(Decimal("0.0001"))),
        "net_trading_pnl": str(pnl.quantize(Decimal("0.0001"))),
        "expected_ending_balance": str(expected.quantize(Decimal("0.0001"))),
        "reconciliation_difference": diff,
    }


def create_manual_account(
    conn: sqlite3.Connection,
    account_name: str,
    environment: str,
    venue: str,
    currency: str,
    starting_balance: Any,
    max_risk_per_trade_pct: float = 1.0,
) -> dict[str, Any]:
    """Create a manual account profile labeled MANUAL_UNVERIFIED (zero API keys required)."""
    env = environment.upper().strip()
    if env not in JOURNAL_ENVIRONMENTS:
        raise ValueError(f"Unsupported environment: {env!r}")
    sb = _dec(starting_balance, "starting_balance")
    if sb < 0:
        raise ValueError("starting_balance must be >= 0")
    ensure_journal_schema(conn)
    account_id = "acct-" + uuid.uuid4().hex[:12]
    ver = "MANUAL_UNVERIFIED" if env == "MANUAL_REAL_ACCOUNT" else "LOCAL_RECORDED"
    now = datetime.now(UTC).isoformat()
    conn.execute(
        """
        INSERT INTO p36_journal_accounts (
            account_id, account_name, environment, venue, currency,
            starting_balance, verification_status, max_risk_per_trade_pct, created_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (account_id, account_name.strip(), env, venue.upper().strip(), currency.upper().strip(), str(sb), ver, float(max_risk_per_trade_pct), now),
    )
    conn.commit()
    return {
        "account_id": account_id,
        "account_name": account_name.strip(),
        "environment": env,
        "verification_status": ver,
        "execution_allowed": False,
    }


def record_manual_trade(
    conn: sqlite3.Connection,
    account_id: str,
    environment: str,
    venue: str,
    instrument: str,
    direction: str,
    entry_price: Any,
    entry_qty: Any,
    initial_risk_amount: Any | None = None,
    has_causal_feature_snapshot: bool = False,
    notes: str = "",
) -> dict[str, Any]:
    """Record a manual OPEN trade without submitting any broker order."""
    ep = _dec(entry_price, "entry_price")
    eq = _dec(entry_qty, "entry_qty")
    if ep <= 0 or eq <= 0:
        raise ValueError("entry_price and entry_qty must be > 0")
    env = environment.upper().strip()
    if env not in JOURNAL_ENVIRONMENTS:
        raise ValueError(f"Unsupported environment: {env!r}")
    side = direction.upper().strip()
    if side not in {"LONG", "SHORT", "BUY", "SELL"}:
        raise ValueError(f"Invalid direction: {direction!r}")
    norm_side = "LONG" if side in {"LONG", "BUY"} else "SHORT"
    ensure_journal_schema(conn)
    trade_id = "trd-" + uuid.uuid4().hex[:12]
    now = datetime.now(UTC).isoformat()
    learn_elig = "MODEL_TRAINING_ELIGIBLE" if has_causal_feature_snapshot else "BEHAVIOR_ANALYSIS_ONLY"
    conn.execute(
        """
        INSERT INTO p36_journal_trades (
            trade_id, account_id, environment, venue, instrument, direction, status,
            entry_price, entry_qty, remaining_qty, avg_exit_price, closed_qty,
            gross_pnl, total_costs, net_pnl, initial_risk_amount, r_multiple,
            economic_outcome, learning_eligibility, entry_ts_utc, exit_ts_utc, notes, created_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, NULL, '0', NULL, '0', NULL, ?, NULL, 'UNRESOLVED', ?, ?, NULL, ?, ?)
        """,
        (
            trade_id, account_id, env, venue.upper().strip(), instrument.upper().strip(), norm_side,
            str(ep), str(eq), str(eq), None if initial_risk_amount is None else str(_dec(initial_risk_amount, "initial_risk_amount")),
            learn_elig, now, notes, now,
        ),
    )
    conn.commit()
    return {
        "trade_id": trade_id,
        "status": "OPEN",
        "learning_eligibility": learn_elig,
        "execution_allowed": False,
    }


def apply_trade_exit(
    conn: sqlite3.Connection,
    trade_id: str,
    exit_price: Any,
    exit_qty: Any,
    exit_costs: Any = "0",
) -> dict[str, Any]:
    """Record a partial or full manual exit; prevents quantity over-closure."""
    ensure_journal_schema(conn)
    row = conn.execute(
        "SELECT direction, entry_price, remaining_qty, closed_qty, avg_exit_price, gross_pnl, total_costs, initial_risk_amount "
        "FROM p36_journal_trades WHERE trade_id = ?",
        (trade_id,),
    ).fetchone()
    if not row:
        raise ValueError(f"Unknown trade_id: {trade_id}")
    direction, entry_p, rem_q_s, closed_q_s, avg_xp_s, gross_s, costs_s, init_risk_s = row
    rem_q = _dec(rem_q_s, "remaining_qty")
    xq = _dec(exit_qty, "exit_qty")
    xp = _dec(exit_price, "exit_price")
    xc = _dec(exit_costs, "exit_costs")
    if xq <= 0 or xq > rem_q:
        raise ValueError(f"Invalid exit_qty={xq}; remaining_qty={rem_q} (over-closure blocked)")

    leg = calculate_linear_pnl(direction, entry_p, xp, xq, xc)
    prev_closed = _dec(closed_q_s, "closed_qty")
    new_closed = prev_closed + xq
    new_rem = rem_q - xq
    prev_gross = _dec(gross_s or "0", "gross_pnl")
    prev_costs = _dec(costs_s or "0", "total_costs")
    new_gross = prev_gross + _dec(leg["gross_pnl"], "leg_gross")
    new_costs = prev_costs + xc
    new_net = new_gross - new_costs

    if prev_closed == 0 or avg_xp_s is None:
        new_avg_xp = xp
    else:
        new_avg_xp = (_dec(avg_xp_s, "avg_exit_price") * prev_closed + xp * xq) / new_closed

    status = "CLOSED" if new_rem == 0 else "PARTIALLY_CLOSED"
    outcome = classify_economic_outcome(new_net) if status == "CLOSED" else "UNRESOLVED"
    r_mult = calculate_r_multiple(new_net, init_risk_s) if status == "CLOSED" else None
    now = datetime.now(UTC).isoformat()

    conn.execute(
        """
        UPDATE p36_journal_trades
        SET status=?, remaining_qty=?, closed_qty=?, avg_exit_price=?,
            gross_pnl=?, total_costs=?, net_pnl=?, r_multiple=?,
            economic_outcome=?, exit_ts_utc=?
        WHERE trade_id=?
        """,
        (
            status, str(new_rem), str(new_closed), str(new_avg_xp.quantize(Decimal("0.0001"))),
            str(new_gross.quantize(Decimal("0.0001"))), str(new_costs.quantize(Decimal("0.0001"))),
            str(new_net.quantize(Decimal("0.0001"))), r_mult, outcome, now if status == "CLOSED" else None, trade_id,
        ),
    )
    conn.commit()
    return {
        "trade_id": trade_id,
        "status": status,
        "closed_qty": str(new_closed),
        "remaining_qty": str(new_rem),
        "net_pnl": str(new_net.quantize(Decimal("0.0001"))),
        "r_multiple": r_mult,
        "economic_outcome": outcome,
    }


def append_trade_correction(
    conn: sqlite3.Connection,
    trade_id: str,
    field_name: str,
    old_value: str | None,
    new_value: str | None,
    reason: str,
    editor: str = "user",
) -> dict[str, Any]:
    """Append-only correction audit record (preserves original history; never deletes losses)."""
    ensure_journal_schema(conn)
    cid = "cor-" + uuid.uuid4().hex[:12]
    now = datetime.now(UTC).isoformat()
    conn.execute(
        """
        INSERT INTO p36_journal_corrections (
            correction_id, trade_id, field_name, old_value, new_value, reason, editor, created_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (cid, trade_id, field_name, old_value, new_value, reason, editor, now),
    )
    conn.commit()
    return {"correction_id": cid, "trade_id": trade_id, "created_at_utc": now}


def sanitize_csv_cell(value: Any) -> str:
    """Prevent spreadsheet formula injection (CWE-1236) on CSV/Excel exports."""
    s = "" if value is None else str(value)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def classify_trade_mistake(
    risk_violation: bool = False,
    missing_stop_loss: bool = False,
    stop_widened: bool = False,
    is_loss: bool = False,
) -> str:
    """Classify rule adherence without inferring emotional states from transactions."""
    if risk_violation or missing_stop_loss or stop_widened:
        return "VERIFIED_RULE_VIOLATION"
    if is_loss:
        return "NORMAL_STRATEGY_LOSS"
    return "INSUFFICIENT_EVIDENCE"


def format_moti_journal_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    mt5_deals = stats.get("mt5_synced_deals", 0)
    m19_trades = stats.get("m19_trades", 0)
    m17_trades = stats.get("m17_trades", 0)
    return (
        f"Hi Vishesh! Your Phase 36 trading journal shows {mt5_deals} synced MT5 broker deals, "
        f"{m19_trades} internal M19 execution trades, and {m17_trades} paper-trading records. "
        f"Binance authenticated trade history reports AUTHENTICATION_REQUIRED until read-only keys are configured. "
        f"Manual trade recording works without API keys, and live trading remains disabled."
    )
