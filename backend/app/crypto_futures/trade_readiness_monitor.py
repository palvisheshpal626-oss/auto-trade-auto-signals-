"""Persistent Real-Time Trade Readiness Monitor, Manual Position Tracker & Notification Engine.

Safety Locks (immutable):
- shadow_mode=true, live_trading_enabled=false, real_trading_authorized=false
- adapter_capability=DATA_ONLY, min_reward_risk=1.80, execution_allowed=false
- Never places real-money orders. Never fabricates readiness, fills, or win probabilities.
- While system remains at LEVEL 2, qualifying shadow opportunities use RESEARCH ENTRY READY
  (never presented as certified real-money READY TO TRADE).
"""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
from typing import Any
import uuid

from app.crypto_futures.correlation_guard import OpenExposure, evaluate_correlated_exposure
from app.crypto_futures.dynamic_cost_engine import TradeCostInput, evaluate_dynamic_trade_costs
from app.crypto_futures.trade_win_probability_service import evaluate_trade_win_probability

READINESS_ENGINE_VERSION = "readiness-monitor-v1.0.0"
DEFAULT_DB_PATH = Path(__file__).resolve().parents[3] / "data" / "sqlite" / "trading_system.db"

STATE_ANALYZING = "ANALYZING MARKET"
STATE_WAIT_STALE = "WAIT — MARKET DATA STALE"
STATE_WAIT_STRATEGY = "WAIT — STRATEGY NOT VALIDATED"
STATE_WAIT_PROB = "WAIT — INSUFFICIENT PROBABILITY"
STATE_WAIT_RISK = "WAIT — RISK CONDITIONS FAILED"
STATE_WAIT_ENTRY = "WAIT — ENTRY NOT REACHED"
STATE_WAIT_CONFIRM = "WAIT — CONFIRMATION REQUIRED"
STATE_APPROACHING = "APPROACHING ENTRY"
STATE_RESEARCH_READY = "RESEARCH ENTRY READY"
STATE_READY = "READY TO TRADE"
STATE_PLAN_OPENED = "TRADE PLAN OPENED"
STATE_CONFIRMED = "TRADE CONFIRMED"
STATE_MONITORING = "POSITION MONITORING"
STATE_EXIT_DETECTED = "EXIT CONDITION DETECTED"
STATE_CLOSED = "POSITION CLOSED"
STATE_INVALIDATED = "OPPORTUNITY INVALIDATED"
STATE_EXPIRED = "SIGNAL EXPIRED"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    p = str(db_path or DEFAULT_DB_PATH)
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, timeout=10.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.row_factory = sqlite3.Row
    return conn


def ensure_readiness_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS cf_monitored_markets (
            monitor_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL UNIQUE,
            exchange TEXT NOT NULL DEFAULT 'BINANCE_USDM',
            market_type TEXT NOT NULL DEFAULT 'PERPETUAL_FUTURES',
            timeframe TEXT NOT NULL DEFAULT 'H1',
            strategy_id TEXT,
            signal_version TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            moti_alerts_enabled INTEGER NOT NULL DEFAULT 1,
            readiness_state TEXT NOT NULL DEFAULT 'ANALYZING MARKET',
            direction TEXT,
            current_price REAL,
            entry_zone_low REAL,
            entry_zone_high REAL,
            stop_loss REAL,
            take_profit_1 REAL,
            distance_to_entry_pct REAL,
            trade_win_prob_pct REAL,
            experimental_win_prob_pct REAL,
            net_rr REAL,
            blocking_reason TEXT,
            checklist_json TEXT,
            started_at_utc TEXT NOT NULL,
            last_eval_at_utc TEXT,
            next_eval_sec INTEGER NOT NULL DEFAULT 60,
            updated_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS cf_readiness_transitions (
            transition_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            from_state TEXT,
            to_state TEXT NOT NULL,
            reason TEXT,
            episode_key TEXT NOT NULL,
            recorded_at_utc TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_cf_rt_sym ON cf_readiness_transitions(symbol, recorded_at_utc);

        CREATE TABLE IF NOT EXISTS cf_manual_positions (
            position_id TEXT PRIMARY KEY,
            idempotency_key TEXT UNIQUE,
            symbol TEXT NOT NULL,
            exchange TEXT NOT NULL DEFAULT 'BINANCE_USDM',
            direction TEXT NOT NULL,
            entry_price REAL NOT NULL,
            quantity REAL NOT NULL,
            remaining_qty REAL NOT NULL,
            leverage REAL NOT NULL DEFAULT 1.0,
            margin_usdt REAL NOT NULL DEFAULT 0.0,
            stop_loss REAL,
            take_profit_1 REAL,
            take_profit_2 REAL,
            source TEXT NOT NULL DEFAULT 'MANUAL_USER_CONFIRMED',
            status TEXT NOT NULL DEFAULT 'OPEN',
            entry_time_utc TEXT NOT NULL,
            last_mark_price REAL,
            estimated_floating_pnl_usdt REAL,
            estimated_fees_usdt REAL DEFAULT 0.0,
            estimated_funding_usdt REAL DEFAULT 0.0,
            realized_net_pnl_usdt REAL DEFAULT 0.0,
            exit_price REAL,
            exit_reason TEXT,
            closed_at_utc TEXT,
            updated_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS cf_position_audit_log (
            audit_id TEXT PRIMARY KEY,
            position_id TEXT NOT NULL,
            action TEXT NOT NULL,
            details_json TEXT NOT NULL,
            recorded_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS cf_readiness_notifications (
            event_id TEXT PRIMARY KEY,
            dedup_key TEXT UNIQUE,
            symbol TEXT NOT NULL,
            event_type TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'NORMAL',
            message_text TEXT NOT NULL,
            spoken_text TEXT NOT NULL,
            acknowledged INTEGER NOT NULL DEFAULT 0,
            created_at_utc TEXT NOT NULL
        );
        """
    )
    conn.commit()


def _create_notification(
    conn: sqlite3.Connection,
    *,
    symbol: str,
    event_type: str,
    priority: str,
    message_text: str,
    dedup_key: str,
) -> dict[str, Any] | None:
    spoken = message_text if message_text.startswith("Hi Vishesh!") else f"Hi Vishesh! {message_text}"
    existing = conn.execute("SELECT event_id FROM cf_readiness_notifications WHERE dedup_key=?", [dedup_key]).fetchone()
    if existing:
        return None
    eid = f"notif-{uuid.uuid4().hex[:12]}"
    ts = _now_iso()
    conn.execute(
        "INSERT INTO cf_readiness_notifications "
        "(event_id, dedup_key, symbol, event_type, priority, message_text, spoken_text, acknowledged, created_at_utc) "
        "VALUES (?,?,?,?,?,?,?,0,?)",
        (eid, dedup_key, symbol.upper(), event_type, priority, message_text, spoken, ts),
    )
    return {"event_id": eid, "symbol": symbol.upper(), "event_type": event_type, "priority": priority, "spoken_text": spoken, "created_at_utc": ts}


def evaluate_readiness_snapshot(
    *,
    symbol: str,
    direction: str,
    mark_price: float | None,
    spread_bps: float | None,
    funding_bps_per_8h: float | None,
    analysis_age_sec: float | None,
    entry_price: float | None,
    stop_loss: float | None,
    take_profit_1: float | None,
    strategy_validated: bool = False,
    manual_certified: bool = False,
    capital_feasible: bool = True,
    m18_approved: bool = False,
    open_exposures: list[OpenExposure] | None = None,
    corr_matrix: dict[tuple[str, str], float] | None = None,
    candidate_risk_pct: float = 0.50,
    is_expired: bool = False,
    is_invalidated: bool = False,
) -> dict[str, Any]:
    """Deterministic readiness state machine & 12-item checklist (never fabricates READY)."""
    sym = symbol.upper()
    d = direction.upper() if direction else "WAIT"
    is_fresh = analysis_age_sec is not None and analysis_age_sec <= 360.0 and mark_price is not None and mark_price > 0
    dist_pct = None
    in_entry_zone = False
    approaching = False
    if mark_price and mark_price > 0 and entry_price and entry_price > 0:
        dist_pct = round(abs(mark_price - entry_price) / entry_price * 100.0, 3)
        in_entry_zone = dist_pct <= 0.35
        approaching = 0.35 < dist_pct <= 1.25

    dyn_cost: dict[str, Any] | None = None
    net_rr_ok = False
    if d in ("LONG", "SHORT") and entry_price and stop_loss and take_profit_1:
        try:
            dyn_cost = evaluate_dynamic_trade_costs(
                TradeCostInput(
                    direction=d,
                    entry_price=Decimal(str(entry_price)),
                    stop_loss=Decimal(str(stop_loss)),
                    take_profit=Decimal(str(take_profit_1)),
                    spread_bps=Decimal(str(max(0.0, spread_bps if spread_bps is not None else 2.0))),
                    funding_bps_per_8h=Decimal(str(funding_bps_per_8h if funding_bps_per_8h is not None else 1.0)),
                    expected_hold_hours=Decimal("24.0"),
                )
            )
            net_rr_ok = bool(dyn_cost["passes_min_net_rr_1_80"])
        except Exception:
            dyn_cost = None

    prob = evaluate_trade_win_probability(
        symbol=sym,
        direction=d,
        is_fresh=is_fresh,
        strategy_validated=strategy_validated,
        breakeven_required_prob_pct=(float(dyn_cost["breakeven_win_prob"]) * 100.0) if dyn_cost else None,
        net_rr=float(dyn_cost["net_rr"]) if dyn_cost else None,
    )
    prob_ok = bool(prob.get("is_validated"))

    corr_eval = evaluate_correlated_exposure(
        candidate_symbol=sym,
        candidate_direction=d if d in ("LONG", "SHORT") else "LONG",
        candidate_risk_pct=candidate_risk_pct,
        open_positions=list(open_exposures or []),
        corr_matrix=dict(corr_matrix or {}),
    ) if d in ("LONG", "SHORT") else {"allowed": True, "rejection_reasons": []}
    portfolio_ok = bool(corr_eval["allowed"])

    ev_ok = prob.get("expected_net_value_r") is not None and float(prob["expected_net_value_r"]) > 0.0

    checklist = [
        {"condition": "Market direction", "status": "PASSED" if d in ("LONG", "SHORT") else "PENDING"},
        {"condition": "Entry price", "status": "PASSED" if in_entry_zone else ("PENDING" if entry_price else "UNAVAILABLE")},
        {"condition": "Fresh market data", "status": "PASSED" if is_fresh else "FAILED"},
        {"condition": "Volume confirmation", "status": "PENDING"},
        {"condition": "Strategy validation", "status": "PASSED" if strategy_validated else "FAILED"},
        {"condition": "Probability validation", "status": "PASSED" if prob_ok else "UNAVAILABLE"},
        {"condition": "Expected net value", "status": "PASSED" if ev_ok else "UNAVAILABLE"},
        {"condition": "Net reward-to-risk (>=1.80)", "status": "PASSED" if net_rr_ok else ("FAILED" if dyn_cost else "UNAVAILABLE")},
        {"condition": "Capital feasibility", "status": "PASSED" if capital_feasible else "FAILED"},
        {"condition": "Portfolio protection", "status": "PASSED" if portfolio_ok else "FAILED"},
        {"condition": "M18 approval", "status": "PASSED" if m18_approved else "PENDING"},
        {"condition": "Manual signal certification", "status": "PASSED" if manual_certified else "FAILED"},
    ]

    if is_expired:
        state, reason = STATE_EXPIRED, "Signal expiration timestamp has passed."
    elif is_invalidated:
        state, reason = STATE_INVALIDATED, "Setup invalidation condition triggered."
    elif not is_fresh:
        state, reason = STATE_WAIT_STALE, "Market analysis is stale (>360s) or mark price unavailable."
    elif d not in ("LONG", "SHORT"):
        state, reason = STATE_WAIT_CONFIRM, "No directional signal confirmed yet."
    elif not portfolio_ok or not capital_feasible or (dyn_cost is not None and not net_rr_ok):
        reasons = []
        if dyn_cost is not None and not net_rr_ok:
            reasons.append(f"net R:R {dyn_cost['net_rr']} < 1.80")
        if not capital_feasible:
            reasons.append("below min notional / margin")
        if not portfolio_ok:
            reasons.extend(corr_eval.get("rejection_reasons") or ["correlated risk limit"])
        state, reason = STATE_WAIT_RISK, "; ".join(reasons)
    elif not strategy_validated:
        state, reason = STATE_WAIT_STRATEGY, "Strategy has not passed independent validation (LEVEL 2)."
    elif not prob_ok:
        state, reason = STATE_WAIT_PROB, str(prob.get("unavailable_reason") or "Validated probability unavailable.")
    elif not in_entry_zone and approaching:
        state, reason = STATE_APPROACHING, f"Price is {dist_pct:.2f}% from entry zone; waiting for confirmation."
    elif not in_entry_zone:
        state, reason = STATE_WAIT_ENTRY, f"Price is {dist_pct:.2f}% from entry." if dist_pct is not None else "Entry price not set."
    elif manual_certified and m18_approved and ev_ok:
        state, reason = STATE_READY, "All mandatory qualification, probability, and M18 risk gates passed."
    else:
        state, reason = STATE_RESEARCH_READY, "Exploratory shadow readiness only — NOT certified for real money."

    return {
        "symbol": sym,
        "direction": d,
        "readiness_state": state,
        "blocking_reason": reason,
        "mark_price": mark_price,
        "entry_price": entry_price,
        "stop_loss": stop_loss,
        "take_profit_1": take_profit_1,
        "distance_to_entry_pct": dist_pct,
        "net_rr": dyn_cost["net_rr"] if dyn_cost else None,
        "trade_probability": prob,
        "checklist": checklist,
        "trade_now_enabled": state in (STATE_READY, STATE_RESEARCH_READY),
        "is_research_only": state != STATE_READY,
    }


def _fetch_live_row(conn: sqlite3.Connection, symbol: str) -> dict[str, Any]:
    sym = symbol.upper()
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "cf_symbol_analyses" in tables:
        has_sa = "cf_stage_a_quotes" in tables
        sql = (
            "SELECT a.symbol, COALESCE(s.mark_price, a.mark_price) AS mark_price, "
            "COALESCE(s.spread_bps, a.spread_bps) AS spread_bps, "
            "COALESCE(s.funding_rate_bps, a.funding_rate_bps) AS funding_rate_bps, "
            "a.top_direction, a.analyzed_at_utc "
            "FROM cf_symbol_analyses a LEFT JOIN cf_stage_a_quotes s ON s.symbol=a.symbol "
            "WHERE a.symbol=?"
        ) if has_sa else (
            "SELECT symbol, mark_price, spread_bps, funding_rate_bps, top_direction, analyzed_at_utc "
            "FROM cf_symbol_analyses WHERE symbol=?"
        )
        row = conn.execute(sql, [sym]).fetchone()
        if row:
            d = dict(row)
            age = None
            if d.get("analyzed_at_utc"):
                try:
                    age = max(0.0, datetime.now(UTC).timestamp() - datetime.fromisoformat(str(d["analyzed_at_utc"]).replace("Z", "+00:00")).timestamp())
                except Exception:
                    age = None
            d["analysis_age_sec"] = age
            return d
    if "cf_stage_a_quotes" in tables:
        q = conn.execute("SELECT symbol, mark_price, spread_bps, funding_rate_bps FROM cf_stage_a_quotes WHERE symbol=?", [sym]).fetchone()
        if q:
            d = dict(q)
            d.update({"top_direction": "WAIT", "analyzed_at_utc": None, "analysis_age_sec": None})
            return d
    return {"symbol": sym, "mark_price": None, "spread_bps": None, "funding_rate_bps": None, "top_direction": "WAIT", "analysis_age_sec": None}


def start_monitoring(
    *,
    symbol: str,
    timeframe: str = "H1",
    exchange: str = "BINANCE_USDM",
    market_type: str = "PERPETUAL_FUTURES",
    strategy_id: str | None = None,
    signal_version: str | None = None,
    direction: str | None = None,
    entry_price: float | None = None,
    stop_loss: float | None = None,
    take_profit_1: float | None = None,
    moti_alerts_enabled: bool = True,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    conn = _connect(db_path)
    try:
        ensure_readiness_schema(conn)
        live = _fetch_live_row(conn, sym)
        eff_dir = (direction or live.get("top_direction") or "WAIT").upper()
        snap = evaluate_readiness_snapshot(
            symbol=sym,
            direction=eff_dir,
            mark_price=live.get("mark_price"),
            spread_bps=live.get("spread_bps"),
            funding_bps_per_8h=live.get("funding_rate_bps"),
            analysis_age_sec=live.get("analysis_age_sec"),
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit_1=take_profit_1,
        )
        now = _now_iso()
        mid = f"mon-{sym}-{timeframe.upper()}"
        conn.execute(
            "INSERT INTO cf_monitored_markets "
            "(monitor_id, symbol, exchange, market_type, timeframe, strategy_id, signal_version, active, moti_alerts_enabled, "
            "readiness_state, direction, current_price, entry_zone_low, entry_zone_high, stop_loss, take_profit_1, "
            "distance_to_entry_pct, trade_win_prob_pct, experimental_win_prob_pct, net_rr, blocking_reason, checklist_json, "
            "started_at_utc, last_eval_at_utc, next_eval_sec, updated_at_utc) "
            "VALUES (?,?,?,?,?,?,?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,60,?) "
            "ON CONFLICT(symbol) DO UPDATE SET active=1, timeframe=excluded.timeframe, strategy_id=excluded.strategy_id, "
            "moti_alerts_enabled=excluded.moti_alerts_enabled, readiness_state=excluded.readiness_state, "
            "direction=excluded.direction, current_price=excluded.current_price, entry_zone_low=excluded.entry_zone_low, "
            "entry_zone_high=excluded.entry_zone_high, stop_loss=excluded.stop_loss, take_profit_1=excluded.take_profit_1, "
            "distance_to_entry_pct=excluded.distance_to_entry_pct, trade_win_prob_pct=excluded.trade_win_prob_pct, "
            "experimental_win_prob_pct=excluded.experimental_win_prob_pct, net_rr=excluded.net_rr, "
            "blocking_reason=excluded.blocking_reason, checklist_json=excluded.checklist_json, "
            "last_eval_at_utc=excluded.last_eval_at_utc, updated_at_utc=excluded.updated_at_utc",
            (
                mid, sym, exchange, market_type, timeframe.upper(), strategy_id, signal_version,
                1 if moti_alerts_enabled else 0, snap["readiness_state"], snap["direction"],
                snap["mark_price"], entry_price, entry_price, stop_loss, take_profit_1,
                snap["distance_to_entry_pct"],
                snap["trade_probability"].get("trade_win_prob_pct"),
                snap["trade_probability"].get("experimental_win_prob_pct"),
                snap["net_rr"], snap["blocking_reason"], json.dumps(snap["checklist"]),
                now, now, now,
            ),
        )
        notif = _create_notification(
            conn,
            symbol=sym,
            event_type="MONITORING_STARTED",
            priority="NORMAL",
            message_text=f"I have started monitoring {sym} ({timeframe.upper()}). Current status: {snap['readiness_state']}. I will notify you when a qualified opportunity becomes ready.",
            dedup_key=f"mon-start-{sym}-{now[:16]}",
        )
        conn.commit()
        return {"ok": True, "monitor_id": mid, "snapshot": snap, "notification": notif, "execution_allowed": False}
    finally:
        conn.close()


def stop_monitoring(symbol: str, db_path: Path | str | None = None) -> dict[str, Any]:
    sym = symbol.upper()
    conn = _connect(db_path)
    try:
        ensure_readiness_schema(conn)
        cur = conn.execute("UPDATE cf_monitored_markets SET active=0, updated_at_utc=? WHERE symbol=?", (_now_iso(), sym))
        conn.commit()
        return {"ok": True, "symbol": sym, "stopped": cur.rowcount > 0}
    finally:
        conn.close()


def list_monitored_markets(db_path: Path | str | None = None, *, active_only: bool = True) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        ensure_readiness_schema(conn)
        sql = "SELECT * FROM cf_monitored_markets" + (" WHERE active=1" if active_only else "") + " ORDER BY updated_at_utc DESC"
        rows = []
        for r in conn.execute(sql).fetchall():
            d = dict(r)
            try:
                d["checklist"] = json.loads(d.pop("checklist_json") or "[]")
            except Exception:
                d["checklist"] = []
            rows.append(d)
        return rows
    finally:
        conn.close()


def confirm_manual_position(payload: dict[str, Any], db_path: Path | str | None = None) -> dict[str, Any]:
    """Record a user-confirmed external execution (NEVER fabricated, idempotent)."""
    sym = str(payload["symbol"]).upper()
    direction = str(payload["direction"]).upper()
    if direction not in ("LONG", "SHORT"):
        raise ValueError("direction must be LONG or SHORT")
    entry_price = float(payload["entry_price"])
    qty = float(payload["quantity"])
    if entry_price <= 0 or qty <= 0:
        raise ValueError("entry_price and quantity must be positive")
    idem_key = str(payload.get("idempotency_key") or f"{sym}:{direction}:{entry_price}:{qty}:{payload.get('entry_time_utc', '')}")

    conn = _connect(db_path)
    try:
        ensure_readiness_schema(conn)
        dup = conn.execute("SELECT * FROM cf_manual_positions WHERE idempotency_key=?", [idem_key]).fetchone()
        if dup:
            return {"ok": True, "duplicate": True, "position": dict(dup)}
        pid = f"man-{uuid.uuid4().hex[:12]}"
        now = _now_iso()
        lev = max(1.0, float(payload.get("leverage") or 1.0))
        margin = float(payload.get("margin_usdt") or round((entry_price * qty) / lev, 4))
        conn.execute(
            "INSERT INTO cf_manual_positions "
            "(position_id, idempotency_key, symbol, exchange, direction, entry_price, quantity, remaining_qty, "
            "leverage, margin_usdt, stop_loss, take_profit_1, take_profit_2, source, status, entry_time_utc, updated_at_utc) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'MANUAL_USER_CONFIRMED','OPEN',?,?)",
            (
                pid, idem_key, sym, str(payload.get("exchange") or "BINANCE_USDM"), direction,
                entry_price, qty, qty, lev, margin,
                payload.get("stop_loss"), payload.get("take_profit_1"), payload.get("take_profit_2"),
                str(payload.get("entry_time_utc") or now), now,
            ),
        )
        conn.execute(
            "INSERT INTO cf_position_audit_log (audit_id, position_id, action, details_json, recorded_at_utc) VALUES (?,?,?,?,?)",
            (f"aud-{uuid.uuid4().hex[:10]}", pid, "CONFIRM_OPEN", json.dumps(payload), now),
        )
        _create_notification(
            conn,
            symbol=sym,
            event_type="POSITION_CONFIRMED",
            priority="HIGH",
            message_text=f"Position confirmed: {sym} {direction} qty {qty} at {entry_price}. I am now monitoring your position.",
            dedup_key=f"pos-conf-{pid}",
        )
        conn.commit()
        row = dict(conn.execute("SELECT * FROM cf_manual_positions WHERE position_id=?", [pid]).fetchone())
        return {"ok": True, "duplicate": False, "position": row, "execution_allowed": False}
    finally:
        conn.close()


def list_manual_positions(db_path: Path | str | None = None, *, status: str | None = None) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        ensure_readiness_schema(conn)
        if status:
            rows = conn.execute("SELECT * FROM cf_manual_positions WHERE status=? ORDER BY updated_at_utc DESC", [status.upper()]).fetchall()
        else:
            rows = conn.execute("SELECT * FROM cf_manual_positions ORDER BY updated_at_utc DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            if d["status"] == "OPEN":
                live = _fetch_live_row(conn, d["symbol"])
                mp = live.get("mark_price")
                if mp is not None and mp > 0:
                    d["last_mark_price"] = mp
                    sign = 1.0 if d["direction"] == "LONG" else -1.0
                    est_pnl = (mp - d["entry_price"]) * d["remaining_qty"] * sign
                    d["estimated_floating_pnl_usdt"] = round(est_pnl, 4)
                    d["pnl_source"] = "ESTIMATED_FROM_PUBLIC_MARK_PRICE"
            out.append(d)
        return out
    finally:
        conn.close()


def close_manual_position(
    position_id: str,
    *,
    exit_price: float,
    closed_qty: float | None = None,
    fees_usdt: float = 0.0,
    funding_usdt: float = 0.0,
    exit_reason: str = "USER_CONFIRMED_CLOSE",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Record partial or full user-confirmed exit with immutable audit trail."""
    if exit_price <= 0:
        raise ValueError("exit_price must be positive")
    conn = _connect(db_path)
    try:
        ensure_readiness_schema(conn)
        row = conn.execute("SELECT * FROM cf_manual_positions WHERE position_id=?", [position_id]).fetchone()
        if not row:
            raise KeyError(f"Position not found: {position_id}")
        p = dict(row)
        rem = float(p["remaining_qty"])
        c_qty = rem if closed_qty is None else min(rem, max(0.0, float(closed_qty)))
        if c_qty <= 0:
            raise ValueError("closed_qty must be positive")
        sign = 1.0 if p["direction"] == "LONG" else -1.0
        gross = (exit_price - float(p["entry_price"])) * c_qty * sign
        net = gross - float(fees_usdt) - float(funding_usdt)
        new_rem = max(0.0, rem - c_qty)
        new_status = "CLOSED" if new_rem <= 1e-12 else "OPEN"
        total_realized = float(p["realized_net_pnl_usdt"] or 0.0) + net
        now = _now_iso()
        conn.execute(
            "UPDATE cf_manual_positions SET remaining_qty=?, status=?, realized_net_pnl_usdt=?, "
            "estimated_fees_usdt=COALESCE(estimated_fees_usdt,0)+?, estimated_funding_usdt=COALESCE(estimated_funding_usdt,0)+?, "
            "exit_price=?, exit_reason=?, closed_at_utc=?, updated_at_utc=? WHERE position_id=?",
            (
                new_rem, new_status, round(total_realized, 4), float(fees_usdt), float(funding_usdt),
                exit_price, exit_reason, now if new_status == "CLOSED" else p["closed_at_utc"], now, position_id,
            ),
        )
        action = "CONFIRM_FULL_CLOSE" if new_status == "CLOSED" else "CONFIRM_PARTIAL_CLOSE"
        conn.execute(
            "INSERT INTO cf_position_audit_log (audit_id, position_id, action, details_json, recorded_at_utc) VALUES (?,?,?,?,?)",
            (f"aud-{uuid.uuid4().hex[:10]}", position_id, action, json.dumps({"exit_price": exit_price, "closed_qty": c_qty, "net_pnl_usdt": round(net, 4), "exit_reason": exit_reason}), now),
        )
        conn.commit()
        updated = dict(conn.execute("SELECT * FROM cf_manual_positions WHERE position_id=?", [position_id]).fetchone())
        return {"ok": True, "action": action, "position": updated, "chunk_net_pnl_usdt": round(net, 4)}
    finally:
        conn.close()


def list_notifications(db_path: Path | str | None = None, *, unread_only: bool = False, limit: int = 50) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        ensure_readiness_schema(conn)
        sql = "SELECT * FROM cf_readiness_notifications" + (" WHERE acknowledged=0" if unread_only else "") + " ORDER BY created_at_utc DESC LIMIT ?"
        return [dict(r) for r in conn.execute(sql, [max(1, min(200, int(limit)))]).fetchall()]
    finally:
        conn.close()


def acknowledge_notification(event_id: str, db_path: Path | str | None = None) -> dict[str, Any]:
    conn = _connect(db_path)
    try:
        ensure_readiness_schema(conn)
        cur = conn.execute("UPDATE cf_readiness_notifications SET acknowledged=1 WHERE event_id=?", [event_id])
        conn.commit()
        return {"ok": True, "event_id": event_id, "updated": cur.rowcount > 0}
    finally:
        conn.close()
