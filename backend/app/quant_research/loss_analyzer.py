"""Loss Root-Cause Analysis Engine & Post-Trade Review (Phases 2 & 11)."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field


class LossAuditRecord(BaseModel):
    trade_id: str
    position_ticket: int | None = None
    signal_id: str | None = None
    signal_timestamp_utc: str | None = None
    symbol: str
    timeframe: str = "UNAVAILABLE"
    direction: str
    strategy_id: str
    strategy_version: str = "1.0.0"
    entry_price: float
    exit_price: float
    actual_lot_size: float
    stop_loss: float | None = None
    take_profit: float | None = None
    entry_reason: str = "UNAVAILABLE"
    exit_reason: str
    initial_monetary_risk_usd: float | None = None
    actual_net_pnl_usd: float
    spread_points: float | None = None
    commission_usd: float = 0.0
    swap_usd: float = 0.0
    slippage_points: float | None = None
    holding_minutes: float | None = None
    session: str = "UNKNOWN"
    market_regime: str = "UNKNOWN"
    higher_tf_direction: str = "UNAVAILABLE"
    indicators_at_entry: str = "UNAVAILABLE"
    smc_at_entry: str = "UNAVAILABLE"
    order_flow_at_entry: str = "UNAVAILABLE"
    news_macro_at_entry: str = "UNAVAILABLE"
    ai_snapshot: str = "UNAVAILABLE"
    risk_validation_result: str = "UNAVAILABLE"
    broker_execution_result: str = "UNAVAILABLE"
    loss_categories: list[str] = Field(default_factory=list)
    avoidable: bool = False
    selection_justified: bool = False
    explanation: str = ""
    closed_at_utc: str = ""


class LossAnalysisReport(BaseModel):
    generated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    account_mode: str = "MT5_DEMO"
    total_closed_trades: int = 0
    total_losing_trades: int = 0
    total_loss_usd: float = 0.0
    avoidable_losses_usd: float = 0.0
    unavoidable_market_losses_usd: float = 0.0
    transaction_costs: dict[str, float] = Field(default_factory=dict)
    main_loss_causes: list[dict[str, Any]] = Field(default_factory=list)
    loss_per_strategy: list[dict[str, Any]] = Field(default_factory=list)
    loss_per_symbol: list[dict[str, Any]] = Field(default_factory=list)
    loss_per_direction: dict[str, float] = Field(default_factory=dict)
    loss_per_session: list[dict[str, Any]] = Field(default_factory=list)
    loss_per_exit_reason: list[dict[str, Any]] = Field(default_factory=list)
    strategies_requiring_suspension: list[str] = Field(default_factory=list)
    losing_trades: list[LossAuditRecord] = Field(default_factory=list)


def _session_label(iso_ts: str | None) -> str:
    if not iso_ts:
        return "UNKNOWN"
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        hr = dt.astimezone(UTC).hour
        if 0 <= hr < 7:
            return "ASIAN"
        if 7 <= hr < 12:
            return "LONDON"
        if 12 <= hr < 16:
            return "LONDON_NY_OVERLAP"
        if 16 <= hr < 21:
            return "NEW_YORK"
        return "ROLLOVER"
    except Exception:
        return "UNKNOWN"


def build_loss_analysis_report(
    services: Any,
    account_mode: str = "MT5_DEMO",
    conservative_risk_cap_usd: float = 400.0,
) -> LossAnalysisReport:
    """Analyze every closed MT5 DEMO trade from real DB & execution records."""
    exe = getattr(services, "execution", None)
    sqlite = getattr(services, "sqlite", None)

    raw_trades = getattr(exe, "trades", []) or []
    trades_list = list(raw_trades.values() if isinstance(raw_trades, dict) else raw_trades)
    raw_orders = getattr(exe, "orders", {}) or {}
    orders_list = list(raw_orders.values() if isinstance(raw_orders, dict) else raw_orders)

    orders_by_ticket: dict[int, Any] = {}
    orders_by_id: dict[str, Any] = {}
    for o in orders_list:
        od = o.model_dump(mode="json") if hasattr(o, "model_dump") else dict(o)
        if od.get("position_ticket"):
            orders_by_ticket[int(od["position_ticket"])] = od
        if od.get("internal_order_id"):
            orders_by_id[str(od["internal_order_id"])] = od

    signals_by_ticket: dict[int, dict[str, Any]] = {}
    if sqlite is not None:
        try:
            with sqlite.transaction() as conn:
                for r in conn.execute("SELECT payload_json FROM fund_manager_signals").fetchall():
                    sd = json.loads(r["payload_json"])
                    if sd.get("position_ticket"):
                        signals_by_ticket[int(sd["position_ticket"])] = sd
        except Exception:
            pass

    validated_strats: set[str] = set()
    strat_gate = getattr(services, "strategy_validation_gate", None)
    if strat_gate is not None:
        validated_strats = strat_gate.validated_strategy_ids()

    mode_trades = [
        (t.model_dump(mode="json") if hasattr(t, "model_dump") else dict(t))
        for t in trades_list
        if str(
            (t.get("execution_mode") if isinstance(t, dict) else getattr(t, "execution_mode", ""))
            or ""
        )
        == account_mode
    ]

    losing_records: list[LossAuditRecord] = []
    cause_counts: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"cause": "", "count": 0, "loss_usd": 0.0}
    )
    by_strat: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"strategy_id": "", "trades": 0, "losses": 0, "net_pnl": 0.0}
    )
    by_sym: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"symbol": "", "trades": 0, "losses": 0, "net_pnl": 0.0}
    )
    by_dir: dict[str, float] = defaultdict(float)
    by_sess: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"session": "", "losses": 0, "loss_usd": 0.0}
    )
    by_exit: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"exit_reason": "", "losses": 0, "loss_usd": 0.0}
    )
    total_comm = 0.0
    total_swap = 0.0
    avoidable_usd = 0.0
    market_usd = 0.0

    for td in mode_trades:
        pnl = float(td.get("realized_pnl", 0.0) or 0.0)
        comm = float(td.get("commission", 0.0) or 0.0)
        swap = float(td.get("swap", 0.0) or 0.0)
        total_comm += abs(comm)
        total_swap += abs(swap)

        strat = str(td.get("strategy_id") or "UNKNOWN") or "UNKNOWN"
        sym = str(td.get("symbol") or "UNKNOWN")
        by_strat[strat]["strategy_id"] = strat
        by_strat[strat]["trades"] += 1
        by_strat[strat]["net_pnl"] = round(by_strat[strat]["net_pnl"] + pnl, 2)
        by_sym[sym]["symbol"] = sym
        by_sym[sym]["trades"] += 1
        by_sym[sym]["net_pnl"] = round(by_sym[sym]["net_pnl"] + pnl, 2)

        if pnl >= 0:
            continue

        tkt = int(td.get("position_ticket") or 0)
        order_d = (
            orders_by_id.get(str(td.get("internal_order_id") or ""))
            or orders_by_ticket.get(tkt)
            or {}
        )
        sig_d = signals_by_ticket.get(tkt) or {}

        vol = float(td.get("executed_volume") or 0.0)
        entry_px = float(td.get("entry_price") or 0.0)
        exit_px = float(td.get("exit_price") or 0.0)
        sl_px = order_d.get("actual_sl") or order_d.get("requested_sl")
        tp_px = order_d.get("actual_tp") or order_d.get("requested_tp")
        spread_pts = order_d.get("spread_at_submission")
        slip_pts = order_d.get("slippage_abs")
        init_risk = sig_d.get("risk_amount_currency")

        opened_at = td.get("opened_at_utc")
        closed_at = td.get("closed_at_utc")
        hold_min: float | None = None
        if opened_at and closed_at:
            try:
                t1 = datetime.fromisoformat(str(opened_at).replace("Z", "+00:00"))
                t2 = datetime.fromisoformat(str(closed_at).replace("Z", "+00:00"))
                hold_min = round(max(0.0, (t2 - t1).total_seconds() / 60.0), 2)
            except Exception:
                hold_min = None

        causes: list[str] = []
        avoidable = False
        if abs(pnl) > conservative_risk_cap_usd * 1.15 or vol >= 5.0:
            causes.append("INCORRECT_LOT_CALCULATION")
            causes.append("EXCESSIVE_LEVERAGE_EXPOSURE")
            avoidable = True
        if strat not in validated_strats and strat not in ("MANUAL_TERMINAL",):
            causes.append("UNVALIDATED_OR_WEAK_STRATEGY")
            avoidable = True
        if spread_pts is not None and float(spread_pts) > 25.0:
            causes.append("HIGH_SPREAD")
        if slip_pts is not None and float(slip_pts) > 0.0005:
            causes.append("HIGH_SLIPPAGE")
        if not sig_d:
            causes.append("MISSING_DATA")
        if not causes:
            causes.append("INCORRECT_MARKET_DIRECTION")

        sess = _session_label(closed_at)
        exit_reason = str(td.get("exit_reason") or "UNKNOWN")
        direction = str(td.get("direction") or order_d.get("direction") or "UNKNOWN")

        if avoidable:
            avoidable_usd += abs(pnl)
        else:
            market_usd += abs(pnl)

        for c in causes:
            cause_counts[c]["cause"] = c
            cause_counts[c]["count"] += 1
            cause_counts[c]["loss_usd"] = round(cause_counts[c]["loss_usd"] + abs(pnl), 2)

        by_strat[strat]["losses"] += 1
        by_sym[sym]["losses"] += 1
        by_dir[direction] = round(by_dir[direction] + pnl, 2)
        by_sess[sess]["session"] = sess
        by_sess[sess]["losses"] += 1
        by_sess[sess]["loss_usd"] = round(by_sess[sess]["loss_usd"] + abs(pnl), 2)
        by_exit[exit_reason]["exit_reason"] = exit_reason
        by_exit[exit_reason]["losses"] += 1
        by_exit[exit_reason]["loss_usd"] = round(by_exit[exit_reason]["loss_usd"] + abs(pnl), 2)

        losing_records.append(
            LossAuditRecord(
                trade_id=str(td.get("trade_id") or ""),
                position_ticket=tkt or None,
                signal_id=sig_d.get("signal_id"),
                signal_timestamp_utc=sig_d.get("created_at_utc"),
                symbol=sym,
                timeframe=str(sig_d.get("timeframe") or "UNAVAILABLE"),
                direction=direction,
                strategy_id=strat,
                entry_price=entry_px,
                exit_price=exit_px,
                actual_lot_size=vol,
                stop_loss=float(sl_px) if sl_px else None,
                take_profit=float(tp_px) if tp_px else None,
                entry_reason=str(sig_d.get("analysis_summary") or "UNAVAILABLE"),
                exit_reason=exit_reason,
                initial_monetary_risk_usd=float(init_risk) if init_risk else None,
                actual_net_pnl_usd=round(pnl, 2),
                spread_points=float(spread_pts) if spread_pts is not None else None,
                commission_usd=comm,
                swap_usd=swap,
                slippage_points=float(slip_pts) if slip_pts is not None else None,
                holding_minutes=hold_min,
                session=sess,
                risk_validation_result=str(order_d.get("active_risk_mode") or "UNAVAILABLE"),
                broker_execution_result=(
                    f"retcode={order_d.get('retcode', 'N/A')} "
                    f"{order_d.get('broker_comment', '')}"
                ).strip(),
                loss_categories=causes,
                avoidable=avoidable,
                selection_justified=not avoidable,
                explanation=(
                    f"Loss ${abs(pnl):.2f} on {sym} {direction} ({vol} lots, strat={strat}); "
                    f"causes={', '.join(causes)}."
                ),
                closed_at_utc=str(closed_at or ""),
            )
        )

    susp_strats = [
        s["strategy_id"]
        for s in by_strat.values()
        if s["net_pnl"] < 0 and s["strategy_id"] not in ("MANUAL_TERMINAL", "UNKNOWN")
    ]

    return LossAnalysisReport(
        account_mode=account_mode,
        total_closed_trades=len(mode_trades),
        total_losing_trades=len(losing_records),
        total_loss_usd=round(sum(abs(r.actual_net_pnl_usd) for r in losing_records), 2),
        avoidable_losses_usd=round(avoidable_usd, 2),
        unavoidable_market_losses_usd=round(market_usd, 2),
        transaction_costs={
            "total_commission_usd": round(total_comm, 2),
            "total_swap_usd": round(total_swap, 2),
        },
        main_loss_causes=sorted(cause_counts.values(), key=lambda x: x["loss_usd"], reverse=True),
        loss_per_strategy=sorted(by_strat.values(), key=lambda x: x["net_pnl"]),
        loss_per_symbol=sorted(by_sym.values(), key=lambda x: x["net_pnl"]),
        loss_per_direction=dict(by_dir),
        loss_per_session=list(by_sess.values()),
        loss_per_exit_reason=list(by_exit.values()),
        strategies_requiring_suspension=susp_strats,
        losing_trades=losing_records[::-1],
    )
