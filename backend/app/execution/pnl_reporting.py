"""Period-based PnL reporting, Reset PnL, and persistent PnL snapshots (reusing MT5 + SQLiteStore)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

VALID_PERIODS = (
    "LAST_24H",
    "LAST_2D",
    "LAST_4D",
    "LAST_7D",
    "LAST_30D",
    "ALL_TIME",
    "SINCE_LAST_RESET",
)


def _safe_dt(val: Any) -> datetime | None:
    if not val:
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=UTC)
    if isinstance(val, (int, float)) and val > 0:
        return datetime.fromtimestamp(float(val), tz=UTC)
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:
        return None


def _ensure_pnl_tables(sqlite: Any) -> None:
    if sqlite is None:
        return
    with sqlite.transaction() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pnl_reporting_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                reset_timestamp_utc TEXT,
                updated_at_utc TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pnl_snapshots (
                snapshot_id TEXT PRIMARY KEY,
                created_at_utc TEXT NOT NULL,
                trigger_type TEXT NOT NULL,
                period_key TEXT NOT NULL,
                period_start_utc TEXT,
                period_end_utc TEXT NOT NULL,
                total_closed_trades INTEGER NOT NULL,
                wins INTEGER NOT NULL,
                losses INTEGER NOT NULL,
                breakeven INTEGER NOT NULL,
                gross_profit REAL NOT NULL,
                commission REAL NOT NULL,
                swap REAL NOT NULL,
                fees REAL NOT NULL,
                net_pnl REAL NOT NULL,
                win_rate REAL NOT NULL,
                profit_factor REAL,
                avg_win REAL NOT NULL,
                avg_loss REAL NOT NULL,
                max_drawdown_pct REAL,
                balance REAL,
                equity REAL,
                floating_pnl REAL,
                data_status TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            """
        )


def get_reset_timestamp(sqlite: Any) -> str | None:
    if sqlite is None:
        return None
    _ensure_pnl_tables(sqlite)
    conn = sqlite._connect()
    try:
        row = conn.execute(
            "SELECT reset_timestamp_utc FROM pnl_reporting_state WHERE id = 1;"
        ).fetchone()
        return str(row["reset_timestamp_utc"]) if row and row["reset_timestamp_utc"] else None
    finally:
        conn.close()


def _resolve_period_bounds(
    period: str, now: datetime, reset_ts_utc: str | None
) -> tuple[str, datetime | None, datetime]:
    p = str(period or "ALL_TIME").strip().upper()
    if p not in VALID_PERIODS:
        p = "ALL_TIME"
    if p == "LAST_24H":
        return p, now - timedelta(hours=24), now
    if p == "LAST_2D":
        return p, now - timedelta(days=2), now
    if p == "LAST_4D":
        return p, now - timedelta(days=4), now
    if p == "LAST_7D":
        return p, now - timedelta(days=7), now
    if p == "LAST_30D":
        return p, now - timedelta(days=30), now
    if p == "SINCE_LAST_RESET":
        return p, _safe_dt(reset_ts_utc), now
    return "ALL_TIME", None, now


def _collect_reconciled_closed_trades(
    services: Any, now: datetime
) -> tuple[list[dict[str, Any]], str, str | None, float, float | None, float | None]:
    """Collect completed trade lifecycles without double-counting entry/exit or partial fills."""
    exe = getattr(services, "execution", None)
    if exe is None:
        return [], "UNAVAILABLE", "Execution engine unavailable.", 0.0, None, None

    mt5 = getattr(exe, "mt5", None)
    mt5_ok = False
    raw_deals: list[dict[str, Any]] = []
    if mt5 is not None and hasattr(mt5, "history_deals_get"):
        try:
            health = mt5.health_check() if hasattr(mt5, "health_check") else {"status": "connected"}
            if health.get("status") == "connected":
                fetched = mt5.history_deals_get(now - timedelta(days=365), now + timedelta(days=1))
                if fetched is not None:
                    mt5_ok = True
                    for d in fetched:
                        raw_deals.append(
                            dict(d)
                            if isinstance(d, dict)
                            else {
                                "ticket": getattr(d, "ticket", 0),
                                "order": getattr(d, "order", 0),
                                "position_id": getattr(d, "position_id", 0),
                                "symbol": getattr(d, "symbol", ""),
                                "type": getattr(d, "type", 0),
                                "entry": getattr(d, "entry", 0),
                                "volume": getattr(d, "volume", 0.0),
                                "price": getattr(d, "price", 0.0),
                                "profit": getattr(d, "profit", 0.0),
                                "commission": getattr(d, "commission", 0.0),
                                "swap": getattr(d, "swap", 0.0),
                                "fee": getattr(d, "fee", 0.0),
                                "comment": getattr(d, "comment", ""),
                                "time": getattr(d, "time", 0),
                            }
                        )
        except Exception:
            mt5_ok = False

    # Group broker deals by position_id (merges partial fills & entry+exit into one lifecycle)
    deals_by_pos: dict[int, list[dict[str, Any]]] = {}
    for d in raw_deals:
        pid = int(d.get("position_id") or 0)
        if pid <= 0:
            continue
        deals_by_pos.setdefault(pid, []).append(d)

    local_trades_raw = getattr(exe, "trades", []) or []
    local_trades = [
        t.model_dump(mode="json") if hasattr(t, "model_dump") else dict(t)
        for t in (local_trades_raw.values() if isinstance(local_trades_raw, dict) else local_trades_raw)
    ]
    local_by_pos = {
        int(tr.get("position_ticket") or 0): tr
        for tr in local_trades
        if int(tr.get("position_ticket") or 0) > 0
    }

    lifecycles: list[dict[str, Any]] = []
    seen_pos_ids: set[int] = set()

    for pid, pdeals in deals_by_pos.items():
        # entry: 0=IN, 1=OUT, 2=INOUT, 3=OUT_BY
        exit_deals = [d for d in pdeals if int(d.get("entry") or 0) in (1, 2, 3)]
        if not exit_deals:
            continue
        seen_pos_ids.add(pid)
        in_deals = [d for d in pdeals if int(d.get("entry") or 0) == 0]
        entry_dt = min((_safe_dt(d.get("time")) for d in (in_deals or pdeals)), default=None)
        exit_dt = max((_safe_dt(d.get("time")) for d in exit_deals), default=None)
        gross = round(sum(float(d.get("profit") or 0.0) for d in pdeals), 2)
        comm = round(sum(float(d.get("commission") or 0.0) for d in pdeals), 2)
        swap = round(sum(float(d.get("swap") or 0.0) for d in pdeals), 2)
        fees = round(sum(float(d.get("fee") or 0.0) for d in pdeals), 2)
        net = round(gross + comm + swap + fees, 2)
        loc = local_by_pos.get(pid, {})
        vol = round(sum(float(d.get("volume") or 0.0) for d in exit_deals), 4)
        first_in = in_deals[0] if in_deals else pdeals[0]
        last_out = exit_deals[-1]
        direction = loc.get("direction") or ("BUY" if int(first_in.get("type") or 0) == 0 else "SELL")
        lifecycles.append(
            {
                "trade_id": loc.get("trade_id") or f"mt5-pos-{pid}",
                "position_id": pid,
                "symbol": loc.get("symbol") or str(last_out.get("symbol") or ""),
                "direction": direction,
                "strategy_id": loc.get("strategy_id") or "MT5_BROKER",
                "volume": loc.get("executed_volume") or vol,
                "entry_price": loc.get("entry_price") or float(first_in.get("price") or 0.0),
                "exit_price": loc.get("exit_price") or float(last_out.get("price") or 0.0),
                "gross_profit": gross,
                "commission": comm,
                "swap": swap,
                "fees": fees,
                "net_pnl": net,
                "entry_time_utc": entry_dt.isoformat() if entry_dt else loc.get("opened_at_utc"),
                "exit_time_utc": exit_dt.isoformat() if exit_dt else loc.get("closed_at_utc"),
                "exit_ts": exit_dt,
                "reconciliation_status": "RECONCILED",
            }
        )

    for tr in local_trades:
        pid = int(tr.get("position_ticket") or 0)
        if pid > 0 and pid in seen_pos_ids:
            continue
        exit_dt = _safe_dt(tr.get("closed_at_utc"))
        comm = round(float(tr.get("commission") or 0.0), 2)
        swap = round(float(tr.get("swap") or 0.0), 2)
        fees = round(float(tr.get("fees") or 0.0), 2)
        net = round(float(tr.get("realized_pnl") or 0.0), 2)
        gross = round(net - comm - swap - fees, 2)
        lifecycles.append(
            {
                "trade_id": tr.get("trade_id"),
                "position_id": pid or None,
                "symbol": tr.get("symbol"),
                "direction": tr.get("direction"),
                "strategy_id": tr.get("strategy_id") or "UNKNOWN",
                "volume": tr.get("executed_volume"),
                "entry_price": tr.get("entry_price"),
                "exit_price": tr.get("exit_price"),
                "gross_profit": gross,
                "commission": comm,
                "swap": swap,
                "fees": fees,
                "net_pnl": net,
                "entry_time_utc": tr.get("opened_at_utc"),
                "exit_time_utc": exit_dt.isoformat() if exit_dt else tr.get("closed_at_utc"),
                "exit_ts": exit_dt,
                "reconciliation_status": "LOCAL_ONLY",
            }
        )

    open_positions = [
        p.model_dump(mode="json")
        if hasattr(p, "model_dump")
        else (dict(p) if isinstance(p, dict) else vars(p))
        for p in (getattr(exe, "positions", {}) or {}).values()
        if str(getattr(p, "status", p.get("status") if isinstance(p, dict) else "")) == "OPEN"
    ]
    floating_pnl = round(sum(float(p.get("floating_pnl") or 0.0) for p in open_positions), 2)

    acct = mt5.get_account_info() if mt5 is not None and hasattr(mt5, "get_account_info") else None
    balance = float(acct["balance"]) if acct and acct.get("balance") is not None else None
    equity = float(acct["equity"]) if acct and acct.get("equity") is not None else None

    if mt5_ok:
        data_status = "VERIFIED"
        warning = None
    elif lifecycles:
        data_status = "PARTIAL"
        warning = "MT5 broker deal history unavailable; displaying local execution records only."
    else:
        data_status = "UNAVAILABLE"
        warning = "MT5 broker deal history unavailable; realized PnL cannot be verified."

    return lifecycles, data_status, warning, floating_pnl, balance, equity


def build_period_pnl_report(
    services: Any,
    period: str = "ALL_TIME",
    *,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    now = now_utc or datetime.now(UTC)
    sqlite = getattr(services, "sqlite", None)
    reset_ts = get_reset_timestamp(sqlite)
    period_key, start_dt, end_dt = _resolve_period_bounds(period, now, reset_ts)

    lifecycles, data_status, warning, floating_pnl, balance, equity = _collect_reconciled_closed_trades(
        services, now
    )

    filtered: list[dict[str, Any]] = []
    for t in lifecycles:
        ex_dt = t.get("exit_ts")
        if ex_dt is None:
            continue
        if start_dt is not None and ex_dt < start_dt:
            continue
        if ex_dt > end_dt:
            continue
        clean = {k: v for k, v in t.items() if k != "exit_ts"}
        filtered.append(clean)

    filtered.sort(key=lambda x: str(x.get("exit_time_utc") or ""), reverse=True)

    wins_list = [float(t["net_pnl"]) for t in filtered if float(t["net_pnl"]) > 0]
    losses_list = [float(t["net_pnl"]) for t in filtered if float(t["net_pnl"]) < 0]
    breakeven_n = sum(1 for t in filtered if float(t["net_pnl"]) == 0.0)

    total_n = len(filtered)
    wins_n = len(wins_list)
    losses_n = len(losses_list)

    gross_profit = round(sum(float(t["gross_profit"]) for t in filtered), 2)
    commission = round(sum(float(t["commission"]) for t in filtered), 2)
    swap = round(sum(float(t["swap"]) for t in filtered), 2)
    fees = round(sum(float(t["fees"]) for t in filtered), 2)
    net_pnl = round(sum(float(t["net_pnl"]) for t in filtered), 2)

    win_rate = round((wins_n / total_n) * 100.0, 2) if total_n > 0 else 0.0
    avg_win = round(sum(wins_list) / wins_n, 2) if wins_n > 0 else 0.0
    avg_loss = round(sum(losses_list) / losses_n, 2) if losses_n > 0 else 0.0

    pos_sum = sum(wins_list)
    neg_sum = abs(sum(losses_list))
    profit_factor = round(pos_sum / neg_sum, 2) if neg_sum > 0 else (round(pos_sum, 2) if pos_sum > 0 else 0.0)

    # Max drawdown across chronological period trades
    max_dd_pct: float | None = None
    if total_n >= 1:
        base_cap = balance if (balance and balance > 0) else 10000.0
        running = base_cap
        peak = base_cap
        max_dd = 0.0
        for t in reversed(filtered):
            running += float(t["net_pnl"])
            if running > peak:
                peak = running
            if peak > 0:
                dd = ((peak - running) / peak) * 100.0
                if dd > max_dd:
                    max_dd = dd
        max_dd_pct = round(max_dd, 2)

    return {
        "period_key": period_key,
        "period_start_utc": start_dt.isoformat() if start_dt else None,
        "period_end_utc": end_dt.isoformat(),
        "reset_timestamp_utc": reset_ts,
        "data_status": data_status,
        "data_warning": warning,
        "total_closed_trades": total_n,
        "winning_trades": wins_n,
        "losing_trades": losses_n,
        "breakeven_trades": breakeven_n,
        "win_rate": win_rate,
        "realized_gross_profit": gross_profit,
        "commission": commission,
        "swap": swap,
        "fees": fees,
        "realized_net_pnl": net_pnl,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "profit_factor": profit_factor,
        "max_drawdown_pct": max_dd_pct,
        "floating_pnl": floating_pnl,
        "account_balance": balance,
        "account_equity": equity,
        "trades": filtered,
    }


def save_pnl_snapshot(
    services: Any,
    *,
    period: str = "SINCE_LAST_RESET",
    trigger_type: str = "MANUAL_RESET",
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    now = now_utc or datetime.now(UTC)
    sqlite = getattr(services, "sqlite", None)
    _ensure_pnl_tables(sqlite)
    report = build_period_pnl_report(services, period=period, now_utc=now)
    snap_id = f"pnl-snap-{now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    snap = {
        "snapshot_id": snap_id,
        "created_at_utc": now.isoformat(),
        "trigger_type": trigger_type,
        **report,
    }
    if sqlite is not None:
        with sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO pnl_snapshots (
                    snapshot_id, created_at_utc, trigger_type, period_key,
                    period_start_utc, period_end_utc, total_closed_trades,
                    wins, losses, breakeven, gross_profit, commission, swap, fees,
                    net_pnl, win_rate, profit_factor, avg_win, avg_loss,
                    max_drawdown_pct, balance, equity, floating_pnl, data_status, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    snap_id,
                    snap["created_at_utc"],
                    trigger_type,
                    report["period_key"],
                    report["period_start_utc"],
                    report["period_end_utc"],
                    report["total_closed_trades"],
                    report["winning_trades"],
                    report["losing_trades"],
                    report["breakeven_trades"],
                    report["realized_gross_profit"],
                    report["commission"],
                    report["swap"],
                    report["fees"],
                    report["realized_net_pnl"],
                    report["win_rate"],
                    report["profit_factor"],
                    report["avg_win"],
                    report["avg_loss"],
                    report["max_drawdown_pct"],
                    report["account_balance"],
                    report["account_equity"],
                    report["floating_pnl"],
                    report["data_status"],
                    json.dumps(snap),
                ),
            )
    return snap


def reset_pnl_reporting_period(
    services: Any, *, now_utc: datetime | None = None
) -> dict[str, Any]:
    now = now_utc or datetime.now(UTC)
    sqlite = getattr(services, "sqlite", None)
    _ensure_pnl_tables(sqlite)
    snapshot = save_pnl_snapshot(
        services, period="SINCE_LAST_RESET", trigger_type="MANUAL_RESET", now_utc=now
    )
    new_reset_iso = now.isoformat()
    if sqlite is not None:
        with sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO pnl_reporting_state (id, reset_timestamp_utc, updated_at_utc)
                VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    reset_timestamp_utc = excluded.reset_timestamp_utc,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (new_reset_iso, new_reset_iso),
            )
    refreshed = build_period_pnl_report(services, period="SINCE_LAST_RESET", now_utc=now)
    return {
        "reset_completed": True,
        "reset_timestamp_utc": new_reset_iso,
        "archived_snapshot": snapshot,
        "current_period": refreshed,
    }


def list_pnl_snapshots(sqlite: Any, limit: int = 50) -> list[dict[str, Any]]:
    if sqlite is None:
        return []
    _ensure_pnl_tables(sqlite)
    conn = sqlite._connect()
    try:
        rows = conn.execute(
            """
            SELECT snapshot_id, created_at_utc, trigger_type, period_key,
                   period_start_utc, period_end_utc, total_closed_trades,
                   wins, losses, breakeven, gross_profit, commission, swap, fees,
                   net_pnl, win_rate, profit_factor, avg_win, avg_loss,
                   max_drawdown_pct, balance, equity, floating_pnl, data_status
            FROM pnl_snapshots
            ORDER BY created_at_utc DESC
            LIMIT ?;
            """,
            (max(1, min(limit, 200)),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_pnl_snapshot(sqlite: Any, snapshot_id: str) -> dict[str, Any] | None:
    if sqlite is None:
        return None
    _ensure_pnl_tables(sqlite)
    conn = sqlite._connect()
    try:
        row = conn.execute(
            "SELECT payload_json FROM pnl_snapshots WHERE snapshot_id = ?;",
            (snapshot_id,),
        ).fetchone()
        if not row:
            return None
        return json.loads(row["payload_json"])
    finally:
        conn.close()


def compare_pnl_snapshots(
    sqlite: Any, snapshot_a_id: str, snapshot_b_id: str
) -> dict[str, Any] | None:
    a = get_pnl_snapshot(sqlite, snapshot_a_id)
    b = get_pnl_snapshot(sqlite, snapshot_b_id)
    if a is None or b is None:
        return None
    cost_a = float(a["commission"]) + float(a["swap"]) + float(a["fees"])
    cost_b = float(b["commission"]) + float(b["swap"]) + float(b["fees"])
    return {
        "snapshot_a": a,
        "snapshot_b": b,
        "deltas": {
            "trades_delta": int(b["total_closed_trades"]) - int(a["total_closed_trades"]),
            "net_pnl_delta": round(float(b["realized_net_pnl"]) - float(a["realized_net_pnl"]), 2),
            "gross_profit_delta": round(
                float(b["realized_gross_profit"]) - float(a["realized_gross_profit"]), 2
            ),
            "costs_delta": round(cost_b - cost_a, 2),
            "win_rate_delta": round(float(b["win_rate"]) - float(a["win_rate"]), 2),
            "profit_factor_delta": round(
                float(b["profit_factor"] or 0.0) - float(a["profit_factor"] or 0.0), 2
            ),
        },
    }
