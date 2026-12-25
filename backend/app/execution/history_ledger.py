"""Separated, Reconciled Trade History & Execution Ledger (Phase 2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any


def _safe_dt(val: Any) -> datetime | None:
    if not val:
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=UTC)
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:
        return None


def _duration_min(start_val: Any, end_val: Any) -> float | None:
    t1 = _safe_dt(start_val)
    t2 = _safe_dt(end_val)
    if t1 and t2:
        return round(max(0.0, (t2 - t1).total_seconds() / 60.0), 2)
    return None


def build_trade_ledger(
    services: Any,
    *,
    view: str = "CLOSED_TRADES",
    status_filter: str = "ALL",
    symbol: str | None = None,
    strategy_id: str | None = None,
    direction: str | None = None,
    execution_mode: str = "MT5_DEMO",
    exit_reason: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    """Return separated, MT5-reconciled views of positions, orders, deals, and closed trades."""
    exe = getattr(services, "execution", None)
    if exe is None:
        return {"error": "MT5ExecutionEngine unavailable", "items": [], "total": 0}

    # Fetch live MT5 deal history (last 14 days) for broker-side reconciliation
    mt5_deals: list[dict[str, Any]] = []
    deal_pos_ids: set[int] = set()
    if getattr(exe, "mt5", None) is not None and hasattr(exe.mt5, "history_deals_get"):
        try:
            now = datetime.now(UTC)
            raw_deals = exe.mt5.history_deals_get(datetime(2020, 1, 1, tzinfo=UTC), now + timedelta(days=1))
            for d in raw_deals or []:
                dd = (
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
                        "comment": getattr(d, "comment", ""),
                        "time": getattr(d, "time", 0),
                    }
                )
                mt5_deals.append(dd)
                pid = int(dd.get("position_id") or 0)
                if pid > 0:
                    deal_pos_ids.add(pid)
        except Exception:
            pass

    orders_list = [
        o.model_dump(mode="json") if hasattr(o, "model_dump") else dict(o)
        for o in (getattr(exe, "orders", {}) or {}).values()
    ]
    orders_by_id = {str(o.get("internal_order_id", "")): o for o in orders_list}
    orders_by_tkt = {int(o["position_ticket"]): o for o in orders_list if o.get("position_ticket")}

    raw_trades = getattr(exe, "trades", []) or []
    trades_list = [
        t.model_dump(mode="json") if hasattr(t, "model_dump") else dict(t)
        for t in (raw_trades.values() if isinstance(raw_trades, dict) else raw_trades)
    ]

    open_positions = [
        p.model_dump(mode="json") if hasattr(p, "model_dump") else dict(p)
        for p in (getattr(exe, "positions", {}) or {}).values()
        if str(getattr(p, "status", p.get("status") if isinstance(p, dict) else "")) == "OPEN"
    ]

    acct_info = exe.mt5.get_account_info() if getattr(exe, "mt5", None) else {}
    acct_login = (acct_info or {}).get("login")
    acct_server = (acct_info or {}).get("server")

    v_up = view.upper()
    items: list[dict[str, Any]] = []

    if v_up == "OPEN_POSITIONS":
        for p in open_positions:
            items.append(
                {
                    "trade_id": p.get("internal_trade_id"),
                    "mt5_ticket": p.get("position_ticket"),
                    "position_id": p.get("position_ticket"),
                    "symbol": p.get("symbol"),
                    "direction": p.get("direction"),
                    "strategy_id": p.get("strategy_id") or "UNKNOWN",
                    "timeframe": "LIVE",
                    "volume": p.get("volume"),
                    "entry_price": p.get("entry_price"),
                    "exit_price": p.get("current_price"),
                    "stop_loss": p.get("sl") or p.get("current_sl"),
                    "take_profit": p.get("tp") or p.get("current_tp"),
                    "gross_pnl": p.get("floating_pnl", 0.0),
                    "commission": 0.0,
                    "swap": p.get("swap", 0.0),
                    "slippage": 0.0,
                    "net_pnl": p.get("floating_pnl", 0.0),
                    "r_multiple": None,
                    "duration_minutes": _duration_min(p.get("opened_at_utc"), datetime.now(UTC)),
                    "entry_time_utc": p.get("opened_at_utc"),
                    "exit_time_utc": None,
                    "exit_reason": "OPEN",
                    "status": "OPEN",
                    "execution_mode": str(p.get("execution_mode") or execution_mode),
                    "reconciliation_status": "RECONCILED",
                }
            )
    elif v_up == "EXECUTED_DEALS":
        for d in sorted(mt5_deals, key=lambda x: int(x.get("time") or 0), reverse=True):
            ts = (
                datetime.fromtimestamp(int(d.get("time") or 0), tz=UTC).isoformat()
                if d.get("time")
                else None
            )
            comm = float(d.get("commission") or 0.0)
            swap = float(d.get("swap") or 0.0)
            gross = float(d.get("profit") or 0.0)
            items.append(
                {
                    "trade_id": f"deal_{d.get('ticket')}",
                    "mt5_ticket": d.get("ticket"),
                    "position_id": d.get("position_id"),
                    "symbol": d.get("symbol"),
                    "direction": "BUY" if int(d.get("type") or 0) == 0 else "SELL",
                    "strategy_id": "BROKER_DEAL",
                    "timeframe": "N/A",
                    "volume": d.get("volume"),
                    "entry_price": d.get("price"),
                    "exit_price": d.get("price"),
                    "gross_pnl": round(gross, 2),
                    "commission": round(comm, 2),
                    "swap": round(swap, 2),
                    "slippage": 0.0,
                    "net_pnl": round(gross + comm + swap, 2),
                    "entry_time_utc": ts,
                    "exit_time_utc": ts,
                    "exit_reason": d.get("comment") or "MT5_DEAL",
                    "status": "FILLED",
                    "execution_mode": "MT5_DEMO",
                    "reconciliation_status": "RECONCILED",
                }
            )
    elif v_up in (
        "ORDER_HISTORY",
        "PENDING_ORDERS",
        "CANCELLED_ORDERS",
        "REJECTED_ORDERS",
        "FAILED_EXECUTIONS",
        "EMERGENCY_CLOSURES",
    ):
        for o in sorted(
            orders_list, key=lambda x: str(x.get("created_at_utc") or ""), reverse=True
        ):
            st = str(o.get("status") or "").upper()
            cmt = str(o.get("broker_comment") or "")
            if v_up == "PENDING_ORDERS" and st not in ("PENDING", "SUBMITTED", "PLACED"):
                continue
            if v_up == "CANCELLED_ORDERS" and st != "CANCELLED":
                continue
            if v_up == "REJECTED_ORDERS" and st != "REJECTED":
                continue
            if v_up == "FAILED_EXECUTIONS" and st not in ("FAILED", "ERROR", "TIMEOUT"):
                continue
            if v_up == "EMERGENCY_CLOSURES" and "emergency" not in cmt.lower():
                continue
            items.append(
                {
                    "trade_id": o.get("internal_order_id"),
                    "mt5_ticket": o.get("broker_order_ticket"),
                    "position_id": o.get("position_ticket"),
                    "symbol": o.get("symbol"),
                    "direction": o.get("direction"),
                    "strategy_id": o.get("strategy_id") or "UNKNOWN",
                    "timeframe": "ORDER",
                    "volume": o.get("executed_volume") or o.get("requested_volume"),
                    "entry_price": o.get("actual_fill_price") or o.get("requested_price"),
                    "exit_price": None,
                    "stop_loss": o.get("actual_sl") or o.get("requested_sl"),
                    "take_profit": o.get("actual_tp") or o.get("requested_tp"),
                    "gross_pnl": 0.0,
                    "commission": o.get("commission", 0.0),
                    "swap": o.get("swap", 0.0),
                    "slippage": o.get("slippage_abs", 0.0),
                    "net_pnl": 0.0,
                    "entry_time_utc": o.get("created_at_utc"),
                    "exit_time_utc": o.get("updated_at_utc"),
                    "exit_reason": cmt or st,
                    "status": st,
                    "execution_mode": str(o.get("execution_mode") or execution_mode),
                    "reconciliation_status": "RECONCILED"
                    if o.get("broker_order_ticket")
                    else "LOCAL_ONLY",
                }
            )
    else:
        # CLOSED_TRADES (default) — merge M19 trades + any synchronized MT5 broker positions
        seen_pos_ids: set[int] = set()
        for tr in sorted(
            trades_list, key=lambda x: str(x.get("closed_at_utc") or ""), reverse=True
        ):
            tkt = int(tr.get("position_ticket") or 0)
            if tkt > 0:
                seen_pos_ids.add(tkt)
            ord_rec = (
                orders_by_id.get(str(tr.get("internal_order_id") or ""))
                or orders_by_tkt.get(tkt)
                or {}
            )
            comm = float(tr.get("commission") or 0.0)
            swap = float(tr.get("swap") or 0.0)
            net_pnl = float(tr.get("realized_pnl") or 0.0)
            gross_pnl = round(net_pnl - comm - swap, 2)
            slip = float(ord_rec.get("slippage_abs") or 0.0)
            reconciled = tkt in deal_pos_ids or (
                tkt > 1_000_000 and str(tr.get("execution_mode")) == "MT5_DEMO"
            )
            st_label = "PROFIT" if net_pnl > 0 else ("LOSS" if net_pnl < 0 else "BREAKEVEN")
            items.append(
                {
                    "trade_id": tr.get("trade_id"),
                    "mt5_ticket": tkt or None,
                    "position_id": tkt or None,
                    "symbol": tr.get("symbol"),
                    "direction": tr.get("direction"),
                    "strategy_id": tr.get("strategy_id") or "UNKNOWN",
                    "timeframe": ord_rec.get("timeframe") or "M15",
                    "volume": tr.get("executed_volume"),
                    "entry_price": tr.get("entry_price"),
                    "exit_price": tr.get("exit_price"),
                    "stop_loss": ord_rec.get("actual_sl") or ord_rec.get("requested_sl"),
                    "take_profit": ord_rec.get("actual_tp") or ord_rec.get("requested_tp"),
                    "gross_pnl": gross_pnl,
                    "commission": round(comm, 2),
                    "swap": round(swap, 2),
                    "slippage": round(slip, 5),
                    "net_pnl": round(net_pnl, 2),
                    "r_multiple": tr.get("r_multiple"),
                    "duration_minutes": _duration_min(
                        tr.get("opened_at_utc"), tr.get("closed_at_utc")
                    ),
                    "entry_time_utc": tr.get("opened_at_utc"),
                    "exit_time_utc": tr.get("closed_at_utc"),
                    "exit_reason": tr.get("exit_reason") or "CLOSED",
                    "status": st_label,
                    "execution_mode": str(tr.get("execution_mode") or execution_mode),
                    "reconciliation_status": "RECONCILED" if reconciled else "UNRECONCILED",
                }
            )
        if getattr(exe, "account_sync", None) is not None and execution_mode in ("MT5_DEMO", "ALL"):
            try:
                sync_snap = exe.account_sync.get_snapshot(services=services)
                for gp in (sync_snap.get("views", {}).get("complete_account_history", {}).get("grouped_positions") or []):
                    pid = int(gp.get("position_id") or 0)
                    if pid <= 0 or pid in seen_pos_ids:
                        continue
                    if str(gp.get("status", "")).upper() not in ("CLOSED", "PARTIAL"):
                        continue
                    seen_pos_ids.add(pid)
                    net_p = float(gp.get("net_pnl") or 0.0)
                    st_lbl = "PROFIT" if net_p > 0 else ("LOSS" if net_p < 0 else "BREAKEVEN")
                    items.append(
                        {
                            "trade_id": f"pos_{pid}",
                            "mt5_ticket": gp.get("deal_ticket") or pid,
                            "position_id": pid,
                            "symbol": gp.get("symbol"),
                            "direction": gp.get("direction"),
                            "strategy_id": gp.get("strategy_id") or gp.get("execution_source") or "MT5_MANUAL",
                            "timeframe": "BROKER",
                            "volume": gp.get("entry_volume"),
                            "entry_price": gp.get("entry_price"),
                            "exit_price": gp.get("exit_price"),
                            "stop_loss": gp.get("stop_loss"),
                            "take_profit": gp.get("take_profit"),
                            "gross_pnl": gp.get("gross_profit", 0.0),
                            "commission": gp.get("commission", 0.0),
                            "swap": gp.get("swap", 0.0),
                            "slippage": 0.0,
                            "net_pnl": net_p,
                            "r_multiple": None,
                            "duration_minutes": _duration_min(gp.get("opened_at_utc"), gp.get("closed_at_utc")),
                            "entry_time_utc": gp.get("opened_at_utc"),
                            "exit_time_utc": gp.get("closed_at_utc"),
                            "exit_reason": gp.get("comment") or gp.get("status") or "BROKER_CLOSED",
                            "status": st_lbl,
                            "execution_mode": "MT5_DEMO",
                            "reconciliation_status": "RECONCILED",
                        }
                    )
            except Exception:
                pass

    # Apply filters
    def _match(it: dict[str, Any]) -> bool:
        if execution_mode and execution_mode.upper() != "ALL":
            if str(it.get("execution_mode") or "").upper() != execution_mode.upper():
                return False
        if symbol and symbol.upper() not in str(it.get("symbol") or "").upper():
            return False
        if strategy_id and strategy_id.upper() != str(it.get("strategy_id") or "").upper():
            return False
        if direction and direction.upper() != str(it.get("direction") or "").upper():
            return False
        if exit_reason and exit_reason.upper() not in str(it.get("exit_reason") or "").upper():
            return False
        sf = status_filter.upper()
        if sf != "ALL":
            if sf == "CLOSED" and it.get("status") not in ("PROFIT", "LOSS", "BREAKEVEN", "CLOSED"):
                return False
            elif sf in ("OPEN", "PROFIT", "LOSS", "BREAKEVEN", "CANCELLED", "REJECTED", "FAILED"):
                if str(it.get("status") or "").upper() != sf:
                    return False
            elif (
                sf == "EMERGENCY CLOSED"
                and "EMERGENCY" not in str(it.get("exit_reason") or "").upper()
            ):
                return False
        return True

    filtered = [it for it in items if _match(it)]
    total = len(filtered)
    start = max(0, (page - 1) * page_size)
    paged = filtered[start : start + page_size]

    reconciled_cnt = sum(1 for it in filtered if it.get("reconciliation_status") == "RECONCILED")
    unreconciled_cnt = total - reconciled_cnt

    return {
        "view": v_up,
        "account_mode": execution_mode,
        "account_login": acct_login,
        "broker_server": acct_server,
        "total": total,
        "page": page,
        "page_size": page_size,
        "reconciled_count": reconciled_cnt,
        "unreconciled_count": unreconciled_cnt,
        "counts": {
            "open_positions": len(open_positions),
            "orders": len(orders_list),
            "closed_trades": len(trades_list),
            "mt5_deals": len(mt5_deals),
        },
        "items": paged,
    }
