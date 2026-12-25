"""FastAPI routes for M19 MT5 Execution & Position Management Engine."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.execution.auto_trader import AutoTraderConfig, AutoTraderController
from app.execution.bulk_executor import BulkOrderRequest, parse_bulk_command
from app.execution.engine import MT5ExecutionEngine
from app.execution.models import (
    ApplyMoneySLTPPayload,
    ClosePositionPayload,
    ExecuteApprovedPayload,
    ModifySLTPPayload,
    PartialClosePayload,
    PositionManagementSettings,
    TrailingConfigPayload,
)
from app.risk.models import RiskValidationRequest

router = APIRouter(tags=["M19 MT5 Execution"])


def _exec(request: Request) -> MT5ExecutionEngine:
    return request.app.state.services.execution


class CancelPendingPayload(BaseModel):
    ticket: int


class ModifyPendingPayload(BaseModel):
    price: float | None = None
    sl: float | None = None
    tp: float | None = None
    confirm: bool = False


class BulkClosePayload(BaseModel):
    mode: str = "ALL"  # ALL | SYMBOL | BUY | SELL | SELECTED
    symbol: str | None = None
    count: int | None = Field(default=None, ge=1)
    close_pct: float | None = Field(default=None, gt=0.0, le=100.0)
    position_tickets: list[int] | None = None
    partial_fraction: float = Field(default=1.0, gt=0.0, le=1.0)
    confirm: bool = False


class BulkCommandPayload(BaseModel):
    command: str


class TradingOrderPayload(BaseModel):
    symbol: str
    direction: str = "BUY"
    order_type: str = "MARKET"  # MARKET | LIMIT | STOP
    entry_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    strategy_id: str = "MANUAL_TERMINAL"
    timeframe: str = "M15"
    asset_class: str = "FOREX"
    confirm: bool = False


# --- /api/v1/mt5/* ---


@router.get("/api/v1/mt5/status")
async def get_mt5_status(request: Request) -> dict[str, Any]:
    eng = _exec(request)
    return {
        **eng.mt5.health_check(),
        "account_trade_mode": eng.dispatcher.detect_account_trade_mode().value,
    }


@router.get("/api/v1/mt5/companion-context")
async def get_mt5_companion_context(
    request: Request,
    symbol: str = Query(default="EURUSD"),
    timeframe: str = Query(default="M15"),
    format: str = Query(default="json"),
) -> Any:
    """Return real-time AI regime, signal, and risk context for the native MT5 chart EA."""
    services = request.app.state.services
    eng = services.execution
    tf_key = timeframe.strip().upper()
    regime_label = "UNAVAILABLE"
    trend_dir = "NEUTRAL"
    confidence = 0.0
    signal_action = "NONE"
    reason = "Insufficient live candles"

    try:
        candles = services.ai_engine._get_candles(symbol, timeframe=tf_key)
        if len(candles) >= 30:
            pred = services.ai_engine.regime_engine.predict(symbol, tf_key, candles)
            regime_label = str(
                getattr(pred, "current_regime", None) or getattr(pred, "regime", "UNKNOWN")
            )
            confidence = float(getattr(pred, "confidence", 0.0) or 0.0)
            if len(candles) >= 60:
                ml_res = await services.ai_engine.evaluate_ml(
                    symbol, timeframe=tf_key, candles=candles
                )
                tr_obj = ml_res.get("trend")
                trend_dir = str(
                    getattr(tr_obj, "predicted_direction", None)
                    or getattr(tr_obj, "direction", "NEUTRAL")
                ).upper()
                confidence = float(getattr(tr_obj, "confidence", confidence) or confidence)
                if trend_dir in ("UP", "BULLISH", "BUY"):
                    signal_action = "BUY"
                elif trend_dir in ("DOWN", "BEARISH", "SELL"):
                    signal_action = "SELL"
                else:
                    signal_action = "HOLD"
                reason = f"Regime={regime_label}, Trend={trend_dir}"
            else:
                reason = f"Regime={regime_label} (need >=60 bars for trend)"
    except Exception as exc:
        reason = f"AI context unavailable: {str(exc)[:80]}"

    ov = eng.risk_engine.get_overview()
    kill_active = bool(
        ov.get("global_emergency_stop")
        or (ov.get("kill_switch") or {}).get("global_emergency_stop")
        or getattr(getattr(eng.risk_engine, "kill_switch", None), "global_emergency_stop", False)
    )
    payload = {
        "symbol": symbol,
        "timeframe": tf_key,
        "mt5_connected": bool(eng.mt5.health_check().get("status") == "connected"),
        "execution_mode": str(eng.settings.execution_mode.value),
        "allow_live_execution": bool(eng.settings.allow_live_execution),
        "kill_switch_active": kill_active,
        "regime": regime_label,
        "trend": trend_dir,
        "signal": signal_action,
        "confidence": round(confidence, 4),
        "reason": reason,
        "timestamp_utc": datetime.now(UTC).isoformat(),
    }

    if format.lower() == "kv":
        lines = [f"{k}={v}" for k, v in payload.items()]
        return PlainTextResponse("\n".join(lines) + "\n")
    return payload


@router.post("/api/v1/mt5/connect")
async def connect_mt5(request: Request) -> dict[str, Any]:
    eng = _exec(request)
    ok = eng.mt5.initialize(force=True)
    return {"connected": ok, **eng.mt5.health_check()}


@router.post("/api/v1/mt5/disconnect")
async def disconnect_mt5(request: Request) -> dict[str, Any]:
    eng = _exec(request)
    eng.mt5.shutdown()
    return {"connected": False}


@router.get("/api/v1/mt5/account")
async def get_mt5_account(request: Request) -> dict[str, Any]:
    eng = _exec(request)
    acct = eng.mt5.get_account_info()
    return {
        "connected": eng.mt5.is_connected,
        "account_trade_mode": eng.dispatcher.detect_account_trade_mode().value,
        "account": acct,
    }


@router.get("/api/v1/mt5/symbols")
async def get_mt5_symbols(request: Request) -> list[dict[str, Any]]:
    syms = _exec(request).mt5.symbols_get()
    return [
        {
            "name": getattr(s, "name", ""),
            "digits": getattr(s, "digits", 5),
            "spread": getattr(s, "spread", 0),
        }
        for s in syms[:250]
    ]


@router.get("/api/v1/mt5/orders")
async def list_mt5_orders(request: Request) -> list[dict[str, Any]]:
    items = sorted(
        _exec(request).orders.values(),
        key=lambda o: o.created_at_utc,
        reverse=True,
    )
    return [o.model_dump() for o in items]


@router.get("/api/v1/mt5/orders/{order_id}")
async def get_mt5_order(request: Request, order_id: str) -> dict[str, Any]:
    o = _exec(request).orders.get(order_id)
    if o is None:
        raise HTTPException(status_code=404, detail=f"Execution order '{order_id}' not found.")
    return o.model_dump()


@router.get("/api/v1/mt5/positions")
async def list_mt5_positions(
    request: Request, include_closed: bool = False
) -> list[dict[str, Any]]:
    items = list(_exec(request).positions.values())
    if not include_closed:
        items = [p for p in items if p.status != "CLOSED"]
    return [p.model_dump() for p in items]


@router.get("/api/v1/mt5/positions/{position_id}")
async def get_mt5_position(request: Request, position_id: int) -> dict[str, Any]:
    p = _exec(request).positions.get(position_id)
    if p is None:
        raise HTTPException(status_code=404, detail=f"Position ticket '{position_id}' not found.")
    return p.model_dump()


@router.get("/api/v1/mt5/deals")
async def list_mt5_trades(
    request: Request, limit: int = Query(default=100, ge=1, le=500)
) -> list[dict[str, Any]]:
    return [t.model_dump() for t in _exec(request).trades[:limit]]


# --- /api/v1/execution/* ---


@router.get("/api/v1/execution/status")
async def get_execution_status(request: Request) -> dict[str, Any]:
    return _exec(request).status_summary()


@router.get("/api/v1/execution/settings")
async def get_execution_settings(request: Request) -> dict[str, Any]:
    return _exec(request).settings.model_dump()


@router.put("/api/v1/execution/settings")
async def update_execution_settings(
    request: Request, payload: PositionManagementSettings
) -> dict[str, Any]:
    eng = _exec(request)
    eng.settings = payload
    eng._persist_all()
    return eng.settings.model_dump()


@router.get("/api/v1/execution/history")
async def get_execution_history(
    request: Request, limit: int = Query(default=100, ge=1, le=500)
) -> dict[str, Any]:
    eng = _exec(request)
    sorted_orders = sorted(
        eng.orders.values(),
        key=lambda o: str(getattr(o, "created_at_utc", "")),
        reverse=True,
    )
    return {
        "orders": [o.model_dump() for o in sorted_orders[:limit]],
        "events": [e.model_dump() for e in eng.events[:limit]],
    }


@router.get("/api/v1/execution/trade-ledger")
async def get_reconciled_trade_ledger(
    request: Request,
    view: str = Query(default="CLOSED_TRADES"),
    status_filter: str = Query(default="ALL"),
    symbol: str | None = Query(default=None),
    strategy_id: str | None = Query(default=None),
    direction: str | None = Query(default=None),
    execution_mode: str = Query(default="MT5_DEMO"),
    exit_reason: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    from app.execution.history_ledger import build_trade_ledger

    return build_trade_ledger(
        request.app.state.services,
        view=view,
        status_filter=status_filter,
        symbol=symbol,
        strategy_id=strategy_id,
        direction=direction,
        execution_mode=execution_mode,
        exit_reason=exit_reason,
        page=page,
        page_size=page_size,
    )


@router.post("/api/v1/trading/order")
async def place_guarded_trading_order(
    request: Request, payload: TradingOrderPayload
) -> dict[str, Any]:
    """Unified Trading Workspace order route: strictly enforces M18 Risk -> M19 MT5."""
    if not payload.confirm:
        raise HTTPException(
            status_code=400, detail="Explicit confirm=True required to submit order."
        )
    services = request.app.state.services
    eng = _exec(request)
    if not eng.mt5.is_connected:
        raise HTTPException(
            status_code=503,
            detail="MT5 is DISCONNECTED. Connect MT5 terminal and authorize broker session first.",
        )

    tick = eng.mt5.symbol_info_tick(payload.symbol)
    if tick is None:
        raise HTTPException(
            status_code=503,
            detail=f"No live MT5 tick available for '{payload.symbol}'; trade blocked.",
        )
    bid = float(getattr(tick, "bid", 0.0) or 0.0)
    ask = float(getattr(tick, "ask", 0.0) or 0.0)
    tick_ts = getattr(tick, "time", None)
    quote_ts = (
        datetime.fromtimestamp(float(tick_ts), tz=UTC).isoformat()
        if tick_ts
        else datetime.now(UTC).isoformat()
    )

    direction = payload.direction.upper()
    entry_px = payload.entry_price or (ask if direction == "BUY" else bid)
    acct_mode = eng.settings.execution_mode.value

    intent_id = f"ti_{uuid.uuid4().hex[:12]}"
    risk_req = RiskValidationRequest(
        trade_intent_id=intent_id,
        symbol=payload.symbol,
        asset_class=payload.asset_class,
        timeframe=payload.timeframe,
        direction=direction,
        entry_price=entry_px,
        stop_loss=payload.stop_loss,
        take_profit=payload.take_profit,
        strategy_id=payload.strategy_id,
        account_context=acct_mode,
        bid=bid,
        ask=ask,
        quote_timestamp_utc=quote_ts,
        decision_provenance={
            "source": "TRADING_WORKSPACE",
            "order_type": payload.order_type,
            "submitted_at_utc": datetime.now(UTC).isoformat(),
        },
    )
    risk_res = services.risk_engine.validate_trade_intent(risk_req)
    if not risk_res.approved or risk_res.approved_order is None:
        return {
            "approved": False,
            "executed": False,
            "risk_result": risk_res.model_dump(),
            "message": (
                risk_res.rejection.reason if risk_res.rejection else "Rejected by M18 Risk Engine."
            ),
        }

    order, pos, msg = eng.execute_by_approval_id(
        approval_id=risk_res.approved_order.approval_id,
        order_type=payload.order_type,
        requested_price=payload.entry_price,
    )
    return {
        "approved": True,
        "executed": order is not None
        and order.status.value in ("FILLED", "PENDING", "PARTIAL_FILL"),
        "message": msg,
        "risk_result": risk_res.model_dump(),
        "order": order.model_dump() if order else None,
        "position": pos.model_dump() if pos else None,
    }


@router.post("/api/v1/execution/execute-approved")
async def execute_approved_order(
    request: Request, payload: ExecuteApprovedPayload
) -> dict[str, Any]:
    order, pos, msg = _exec(request).execute_by_approval_id(
        approval_id=payload.approval_id,
        order_type=payload.order_type,
        requested_price=payload.requested_price,
    )
    if order is None:
        raise HTTPException(status_code=403, detail=msg)
    return {
        "message": msg,
        "order": order.model_dump(),
        "position": pos.model_dump() if pos else None,
    }


@router.get("/api/v1/mt5/pending-orders")
async def list_mt5_pending_orders(
    request: Request, symbol: str | None = None
) -> list[dict[str, Any]]:
    eng = _exec(request)
    if not eng.mt5.is_connected:
        return []
    return eng.mt5.orders_get(symbol=symbol)


@router.post("/api/v1/execution/pending/{ticket}/modify")
async def modify_pending_order(
    request: Request, ticket: int, payload: ModifyPendingPayload
) -> dict[str, Any]:
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="Explicit confirm=True required.")
    eng = _exec(request)
    pending = [o for o in eng.mt5.orders_get() if int(o.get("ticket", 0)) == ticket]
    if not pending:
        raise HTTPException(status_code=404, detail=f"Pending order {ticket} not found on MT5.")
    ord_info = pending[0]
    req = {
        "action": 7,  # TRADE_ACTION_MODIFY
        "order": ticket,
        "symbol": ord_info.get("symbol", ""),
        "price": float(
            payload.price if payload.price is not None else ord_info.get("price_open", 0.0)
        ),
        "sl": float(payload.sl if payload.sl is not None else ord_info.get("sl", 0.0)),
        "tp": float(payload.tp if payload.tp is not None else ord_info.get("tp", 0.0)),
    }
    res = eng.mt5.order_send(req)
    consts = eng.mt5.get_trade_constants()
    if not res or int(res.get("retcode", -1)) != consts["TRADE_RETCODE_DONE"]:
        raise HTTPException(status_code=400, detail=f"Modify pending failed: {res}")
    eng._emit_event("PENDING_MODIFIED", f"Modified pending order {ticket}", ticket=ticket)
    return {"modified": True, "ticket": ticket, "result": res}


@router.post("/api/v1/execution/bulk/parse")
async def parse_bulk_trade_command(payload: BulkCommandPayload) -> dict[str, Any]:
    return parse_bulk_command(payload.command).model_dump()


@router.post("/api/v1/execution/bulk/preview")
async def preview_bulk_orders(request: Request, payload: BulkOrderRequest) -> dict[str, Any]:
    return _exec(request).bulk.preview_bulk(payload).model_dump()


@router.post("/api/v1/execution/bulk/execute")
async def execute_bulk_orders(request: Request, payload: BulkOrderRequest) -> dict[str, Any]:
    try:
        return _exec(request).bulk.start_batch(payload).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/v1/execution/bulk/{batch_id}")
async def get_bulk_batch_status(request: Request, batch_id: str) -> dict[str, Any]:
    b = _exec(request).bulk.batches.get(batch_id)
    if b is None:
        raise HTTPException(status_code=404, detail=f"Bulk batch '{batch_id}' not found.")
    return b.model_dump()


@router.post("/api/v1/execution/bulk/{batch_id}/stop")
async def stop_bulk_batch(request: Request, batch_id: str) -> dict[str, Any]:
    b = _exec(request).bulk.emergency_stop(batch_id)
    if b is None:
        raise HTTPException(status_code=404, detail=f"Bulk batch '{batch_id}' not found.")
    return b.model_dump()


def _get_auto_trader(request: Request) -> AutoTraderController:
    svc = request.app.state.services
    if not hasattr(svc, "_auto_trader"):
        svc._auto_trader = AutoTraderController(svc)
    return svc._auto_trader


@router.get("/api/v1/auto-trader/status")
async def get_auto_trader_status(request: Request) -> dict[str, Any]:
    return _get_auto_trader(request).status()


@router.put("/api/v1/auto-trader/mode")
async def set_auto_trader_mode(request: Request, payload: AutoTraderConfig) -> dict[str, Any]:
    try:
        return _get_auto_trader(request).set_mode(payload).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/v1/auto-trader/run-cycle")
async def run_auto_trader_cycle(request: Request) -> dict[str, Any]:
    return await _get_auto_trader(request).run_cycle()


@router.post("/api/v1/auto-trader/stop")
async def stop_auto_trader(request: Request) -> dict[str, Any]:
    ctrl = _get_auto_trader(request)
    ctrl.stop_auto()
    return ctrl.status()


@router.post("/api/v1/execution/positions/bulk-close")
async def bulk_close_positions(request: Request, payload: BulkClosePayload) -> dict[str, Any]:
    if not payload.confirm:
        raise HTTPException(
            status_code=400, detail="Explicit confirm=True required for bulk close."
        )
    eng = _exec(request)
    eng.reconcile_once()
    mode = payload.mode.upper()
    eligible = [
        (t, p)
        for t, p in list(eng.positions.items())
        if p.status == "OPEN"
        and p.volume > 0
        and not (mode == "SYMBOL" and payload.symbol and p.symbol != payload.symbol.upper())
        and not (mode == "BUY" and p.direction != "BUY")
        and not (mode == "SELL" and p.direction != "SELL")
        and not (
            mode == "SELECTED"
            and payload.position_tickets is not None
            and t not in set(payload.position_tickets)
        )
    ]
    if payload.close_pct is not None and payload.close_pct < 100.0:
        target_n = max(1, round(len(eligible) * (payload.close_pct / 100.0)))
        eligible = eligible[:target_n]
    elif payload.count is not None:
        eligible = eligible[: payload.count]

    closed: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for ticket, pos in eligible:
        ok, msg, tr = eng.pos_manager.close_position(
            pos, fraction=payload.partial_fraction, exit_reason=f"BULK_CLOSE_{mode}"
        )
        if ok:
            if tr is not None:
                eng.trades.insert(0, tr)
            closed.append({"ticket": ticket, "symbol": pos.symbol, "message": msg})
        else:
            errors.append({"ticket": ticket, "symbol": pos.symbol, "error": msg})
    eng._persist_all()
    return {"closed_count": len(closed), "closed": closed, "errors": errors}


@router.post("/api/v1/execution/cancel-pending")
async def cancel_pending_order(request: Request, payload: CancelPendingPayload) -> dict[str, Any]:
    ok, msg = _exec(request).cancel_pending_order(payload.ticket)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"cancelled": True, "ticket": payload.ticket}


@router.post("/api/v1/mt5/positions/apply-money-sltp")
async def apply_money_sltp_to_open_positions(
    request: Request, payload: ApplyMoneySLTPPayload
) -> dict[str, Any]:
    try:
        results = _exec(request).apply_money_settings_to_open_positions(
            confirm=payload.confirm, position_ticket=payload.position_ticket
        )
        return {"applied_count": sum(1 for r in results if r.get("applied")), "results": results}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/v1/execution/positions/{position_id}/modify-sl")
async def modify_position_sl(
    request: Request, position_id: int, payload: ModifySLTPPayload
) -> dict[str, Any]:
    eng = _exec(request)
    pos = eng.positions.get(position_id)
    if pos is None:
        raise HTTPException(status_code=404, detail=f"Position {position_id} not found.")
    ok, msg = eng.pos_manager.modify_sl_tp(pos, new_sl=payload.sl)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    eng._persist_all()
    return {"status": msg, "position": pos.model_dump()}


@router.post("/api/v1/execution/positions/{position_id}/modify-tp")
async def modify_position_tp(
    request: Request, position_id: int, payload: ModifySLTPPayload
) -> dict[str, Any]:
    eng = _exec(request)
    pos = eng.positions.get(position_id)
    if pos is None:
        raise HTTPException(status_code=404, detail=f"Position {position_id} not found.")
    ok, msg = eng.pos_manager.modify_sl_tp(pos, new_tp=payload.tp)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    eng._persist_all()
    return {"status": msg, "position": pos.model_dump()}


@router.post("/api/v1/execution/positions/{position_id}/break-even")
async def trigger_break_even(request: Request, position_id: int) -> dict[str, Any]:
    eng = _exec(request)
    pos = eng.positions.get(position_id)
    if pos is None:
        raise HTTPException(status_code=404, detail=f"Position {position_id} not found.")
    ok, msg = eng.pos_manager.apply_break_even(pos, eng.settings)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    eng._persist_all()
    return {"status": msg, "position": pos.model_dump()}


@router.post("/api/v1/execution/positions/{position_id}/trailing")
async def update_trailing_config(
    request: Request, position_id: int, payload: TrailingConfigPayload
) -> dict[str, Any]:
    eng = _exec(request)
    pos = eng.positions.get(position_id)
    if pos is None:
        raise HTTPException(status_code=404, detail=f"Position {position_id} not found.")
    pos.trailing_enabled = payload.enabled
    pos.trailing_distance_pips = payload.distance_pips
    eng._persist_all()
    return {"position": pos.model_dump()}


@router.post("/api/v1/execution/positions/{position_id}/partial-close")
async def partial_close_position(
    request: Request, position_id: int, payload: PartialClosePayload
) -> dict[str, Any]:
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="Explicit confirmation required.")
    eng = _exec(request)
    pos = eng.positions.get(position_id)
    if pos is None:
        raise HTTPException(status_code=404, detail=f"Position {position_id} not found.")
    ok, msg, tr = eng.pos_manager.close_position(
        pos, fraction=payload.fraction, exit_reason="PARTIAL_CLOSE"
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    if tr:
        eng.trades.insert(0, tr)
    eng._persist_all()
    return {"status": msg, "trade": tr.model_dump() if tr else None}


@router.post("/api/v1/execution/positions/{position_id}/close")
async def close_position(
    request: Request, position_id: int, payload: ClosePositionPayload
) -> dict[str, Any]:
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="Explicit confirmation required.")
    eng = _exec(request)
    pos = eng.positions.get(position_id)
    if pos is None:
        raise HTTPException(status_code=404, detail=f"Position {position_id} not found.")
    ok, msg, tr = eng.pos_manager.close_position(pos, fraction=1.0, exit_reason="MANUAL_CLOSE")
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    if tr:
        eng.trades.insert(0, tr)
    eng._persist_all()
    return {"status": msg, "trade": tr.model_dump() if tr else None}


@router.get("/api/v1/execution/reconciliation")
async def get_reconciliation_state(request: Request) -> dict[str, Any]:
    eng = _exec(request)
    return {
        "last_reconciliation_utc": eng.last_reconciliation_utc,
        "interval_seconds": eng.settings.reconciliation_interval_seconds,
        "discrepancies": [d.model_dump() for d in eng.discrepancies[:100]],
    }


@router.post("/api/v1/execution/reconcile")
async def trigger_reconciliation(request: Request) -> dict[str, Any]:
    return _exec(request).reconcile_once()


@router.get("/api/v1/execution/health")
async def get_execution_health(request: Request) -> dict[str, Any]:
    return _exec(request).status_summary()


@router.get("/api/v1/execution/phases/cycle-13")
async def get_cycle_13_phase_dashboard(request: Request) -> dict[str, Any]:
    """Return Cycle 13 baseline, archived historical phase, and strictly isolated Cycle 13 analytics."""
    from app.execution.phase_manager import TradingPhaseManager

    svc = request.app.state.services
    mgr = TradingPhaseManager(svc.sqlite)
    return mgr.get_phase_dashboard(svc)


@router.post("/api/v1/execution/phases/cycle-13/initialize")
async def initialize_cycle_13_phase(request: Request) -> dict[str, Any]:
    """Idempotently archive pre-Cycle-13 history and capture the Cycle 13 DEMO baseline."""
    from app.execution.phase_manager import TradingPhaseManager

    svc = request.app.state.services
    mgr = TradingPhaseManager(svc.sqlite)
    return mgr.initialize_cycle_13(svc)


@router.get("/api/v1/execution/account-sync/snapshot")
async def get_mt5_account_sync_snapshot(
    request: Request,
    symbol: str | None = Query(default=None),
    direction: str | None = Query(default=None),
    status: str | None = Query(default=None),
    pnl_filter: str | None = Query(default=None),
    strategy_id: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> dict[str, Any]:
    """Return complete synchronized MT5 account, open positions, pending orders, and separated history views."""
    svc = request.app.state.services
    return svc.execution.account_sync.get_snapshot(
        symbol=symbol,
        direction=direction,
        status=status,
        pnl_filter=pnl_filter,
        strategy_id=strategy_id,
        date_from=date_from,
        date_to=date_to,
        services=svc,
    )


@router.post("/api/v1/execution/account-sync/now")
async def trigger_mt5_account_sync_now(
    request: Request,
    full: bool = Query(default=False),
) -> dict[str, Any]:
    """Trigger immediate read-only MT5 incremental or full synchronization."""
    return _exec(request).account_sync.sync_once(force_full=full)


@router.websocket("/api/v1/execution/account-sync/ws")
async def mt5_account_sync_websocket(websocket: WebSocket) -> None:
    """Real-time WebSocket stream pushing synchronized MT5 account & history updates."""
    await websocket.accept()
    svc = websocket.app.state.services
    try:
        while True:
            snap = svc.execution.account_sync.get_snapshot(services=svc)
            await websocket.send_json(snap)
            await asyncio.sleep(2.5)
    except WebSocketDisconnect:
        return
    except Exception:
        return
