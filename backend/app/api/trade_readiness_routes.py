"""Read-only + manual-confirmation API routes for Trade Readiness Monitor & Personal Position Tracking.

No real-money orders can be placed through these endpoints (`execution_allowed=False`).
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.crypto_futures.trade_readiness_monitor import (
    READINESS_ENGINE_VERSION,
    acknowledge_notification,
    close_manual_position,
    confirm_manual_position,
    evaluate_readiness_snapshot,
    list_manual_positions,
    list_monitored_markets,
    list_notifications,
    start_monitoring,
    stop_monitoring,
)

router = APIRouter(prefix="/api/v1/readiness", tags=["Trade Readiness & Personal Positions"])


class StartMonitorReq(BaseModel):
    symbol: str
    timeframe: str = "H1"
    exchange: str = "BINANCE_USDM"
    market_type: str = "PERPETUAL_FUTURES"
    strategy_id: str | None = None
    signal_version: str | None = None
    direction: str | None = None
    entry_price: float | None = None
    stop_loss: float | None = None
    take_profit_1: float | None = None
    moti_alerts_enabled: bool = True


class StopMonitorReq(BaseModel):
    symbol: str


class ConfirmPositionReq(BaseModel):
    symbol: str
    direction: str
    entry_price: float
    quantity: float
    leverage: float = 1.0
    margin_usdt: float | None = None
    stop_loss: float | None = None
    take_profit_1: float | None = None
    take_profit_2: float | None = None
    entry_time_utc: str | None = None
    exchange: str = "BINANCE_USDM"
    idempotency_key: str | None = None


class ClosePositionReq(BaseModel):
    exit_price: float
    closed_qty: float | None = None
    fees_usdt: float = 0.0
    funding_usdt: float = 0.0
    exit_reason: str = "USER_CONFIRMED_CLOSE"


@router.get("/status")
def get_readiness_status():
    return {
        "engine_version": READINESS_ENGINE_VERSION,
        "monitored_count": len(list_monitored_markets(active_only=True)),
        "open_manual_positions": len(list_manual_positions(status="OPEN")),
        "unread_notifications": len(list_notifications(unread_only=True)),
        "execution_allowed": False,
    }


@router.post("/monitor/start")
def post_start_monitor(req: StartMonitorReq):
    return start_monitoring(**req.model_dump())


@router.post("/monitor/stop")
def post_stop_monitor(req: StopMonitorReq):
    return stop_monitoring(req.symbol)


@router.get("/monitors")
def get_monitors(active_only: bool = True):
    return {"monitors": list_monitored_markets(active_only=active_only), "execution_allowed": False}


@router.post("/trade-plan")
def post_trade_plan(req: StartMonitorReq):
    """Revalidate current readiness before opening a manual (non-executing) trading plan."""
    from app.crypto_futures.trade_readiness_monitor import _connect, _fetch_live_row, ensure_readiness_schema

    conn = _connect()
    try:
        ensure_readiness_schema(conn)
        live = _fetch_live_row(conn, req.symbol)
    finally:
        conn.close()
    snap = evaluate_readiness_snapshot(
        symbol=req.symbol,
        direction=(req.direction or live.get("top_direction") or "WAIT").upper(),
        mark_price=live.get("mark_price"),
        spread_bps=live.get("spread_bps"),
        funding_bps_per_8h=live.get("funding_rate_bps"),
        analysis_age_sec=live.get("analysis_age_sec"),
        entry_price=req.entry_price,
        stop_loss=req.stop_loss,
        take_profit_1=req.take_profit_1,
    )
    return {
        "ok": True,
        "revalidated": True,
        "snapshot": snap,
        "plan_mode": "CERTIFIED_MANUAL" if not snap["is_research_only"] else "RESEARCH_SHADOW_ONLY",
        "execution_allowed": False,
    }


@router.post("/positions/confirm")
def post_confirm_position(req: ConfirmPositionReq):
    try:
        return confirm_manual_position(req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/positions")
def get_positions(status: str | None = None):
    return {"positions": list_manual_positions(status=status), "execution_allowed": False}


@router.post("/positions/{position_id}/close")
def post_close_position(position_id: str, req: ClosePositionReq):
    try:
        return close_manual_position(position_id, **req.model_dump())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/notifications")
def get_notifications(unread_only: bool = False, limit: int = 50):
    return {"notifications": list_notifications(unread_only=unread_only, limit=limit)}


@router.post("/notifications/{event_id}/ack")
def post_ack_notification(event_id: str):
    return acknowledge_notification(event_id)
