"""FastAPI routes for M17 Paper Trading Engine & Virtual Broker."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.paper_trading.engine import PaperTradingEngine
from app.paper_trading.models import (
    PaperStrategyConfig,
    PaperTradingMode,
    PartialCloseRequest,
    PositionModifyRequest,
    VirtualAccountSettings,
    VirtualOrderRequest,
)

router = APIRouter(prefix="/api/v1/paper", tags=["M17 Paper Trading"])


def _paper(request: Request) -> PaperTradingEngine:
    return request.app.state.services.paper_trading


class StartModePayload(BaseModel):
    mode: PaperTradingMode = PaperTradingMode.AUTOMATED


class ResetPayload(BaseModel):
    confirm: bool = False
    settings: VirtualAccountSettings | None = None


@router.get("/overview")
async def get_paper_overview(request: Request) -> dict[str, Any]:
    return _paper(request).overview()


@router.get("/account")
async def get_paper_account(request: Request) -> dict[str, Any]:
    return _paper(request).broker.recalculate_account().model_dump()


@router.post("/account")
async def configure_paper_account(
    request: Request, settings: VirtualAccountSettings
) -> dict[str, Any]:
    return _paper(request).update_settings(settings).model_dump()


@router.get("/settings")
async def get_paper_settings(request: Request) -> dict[str, Any]:
    return _paper(request).broker.account.settings.model_dump()


@router.put("/settings")
async def update_paper_settings(
    request: Request, settings: VirtualAccountSettings
) -> dict[str, Any]:
    return _paper(request).update_settings(settings).model_dump()


@router.post("/start")
async def start_paper_trading(
    request: Request, payload: StartModePayload | None = None
) -> dict[str, Any]:
    mode = payload.mode if payload else PaperTradingMode.AUTOMATED
    return await _paper(request).start_engine(mode=mode)


@router.post("/pause")
async def pause_paper_trading(request: Request) -> dict[str, Any]:
    return await _paper(request).pause_engine()


@router.post("/resume")
async def resume_paper_trading(request: Request) -> dict[str, Any]:
    return await _paper(request).resume_engine()


@router.post("/stop")
async def stop_paper_trading(request: Request) -> dict[str, Any]:
    return await _paper(request).stop_engine()


@router.post("/reset")
async def reset_paper_account(request: Request, payload: ResetPayload) -> dict[str, Any]:
    try:
        acc = await _paper(request).reset_account(
            confirm=payload.confirm, settings=payload.settings
        )
        return acc.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/orders")
async def list_paper_orders(request: Request) -> list[dict[str, Any]]:
    orders = sorted(
        _paper(request).broker.orders.values(),
        key=lambda o: o.created_at_utc,
        reverse=True,
    )
    return [o.model_dump() for o in orders]


@router.get("/orders/{order_id}")
async def get_paper_order(request: Request, order_id: str) -> dict[str, Any]:
    o = _paper(request).broker.orders.get(order_id)
    if o is None:
        raise HTTPException(status_code=404, detail=f"Virtual order '{order_id}' not found.")
    return o.model_dump()


@router.post("/orders")
async def submit_paper_order(request: Request, payload: VirtualOrderRequest) -> dict[str, Any]:
    try:
        return _paper(request).submit_order(payload).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/orders/{order_id}/cancel")
async def cancel_paper_order(request: Request, order_id: str) -> dict[str, Any]:
    o = _paper(request).broker.cancel_order(order_id)
    if o is None:
        raise HTTPException(status_code=404, detail=f"Virtual order '{order_id}' not found.")
    _paper(request)._persist_all()
    return o.model_dump()


@router.get("/positions")
async def list_paper_positions(
    request: Request, include_closed: bool = False
) -> list[dict[str, Any]]:
    _paper(request).broker.recalculate_account()
    positions = list(_paper(request).broker.positions.values())
    if not include_closed:
        positions = [p for p in positions if p.status.value != "CLOSED"]
    positions.sort(key=lambda p: p.opened_at_utc, reverse=True)
    return [p.model_dump() for p in positions]


@router.get("/positions/{position_id}")
async def get_paper_position(request: Request, position_id: str) -> dict[str, Any]:
    p = _paper(request).broker.positions.get(position_id)
    if p is None:
        raise HTTPException(status_code=404, detail=f"Virtual position '{position_id}' not found.")
    return p.model_dump()


@router.put("/positions/{position_id}")
async def modify_paper_position(
    request: Request, position_id: str, payload: PositionModifyRequest
) -> dict[str, Any]:
    p = _paper(request).modify_position(position_id, payload)
    if p is None:
        raise HTTPException(status_code=404, detail=f"Open position '{position_id}' not found.")
    return p.model_dump()


@router.post("/positions/{position_id}/close")
async def close_paper_position(request: Request, position_id: str) -> dict[str, Any]:
    tr = _paper(request).close_position(position_id, fraction=1.0)
    if tr is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unable to close position '{position_id}' (not found or no valid quote).",
        )
    return tr.model_dump()


@router.post("/positions/{position_id}/partial-close")
async def partial_close_paper_position(
    request: Request, position_id: str, payload: PartialCloseRequest
) -> dict[str, Any]:
    tr = _paper(request).close_position(position_id, fraction=payload.close_fraction)
    if tr is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unable to partial-close position '{position_id}'.",
        )
    return tr.model_dump()


@router.get("/trades")
async def list_paper_trades(
    request: Request, limit: int = Query(default=200, ge=1, le=1000)
) -> list[dict[str, Any]]:
    return [t.model_dump() for t in _paper(request).broker.trades[:limit]]


@router.get("/analytics")
async def get_paper_analytics(request: Request, include_replay: bool = False) -> dict[str, Any]:
    return _paper(request).compute_analytics(include_replay=include_replay).model_dump()


@router.get("/equity-curve")
async def get_paper_equity_curve(request: Request) -> list[dict[str, Any]]:
    return [pt.model_dump() for pt in _paper(request).equity_curve]


@router.get("/leaderboard")
async def get_strategy_leaderboard(
    request: Request, source: str = "COMBINED"
) -> list[dict[str, Any]]:
    return [r.model_dump() for r in _paper(request).get_leaderboard(source=source.upper())]


@router.get("/strategies")
async def list_paper_strategies(request: Request) -> list[dict[str, Any]]:
    return _paper(request).list_strategies()


@router.put("/strategies/{strategy_id}")
async def configure_paper_strategy(
    request: Request, strategy_id: str, payload: PaperStrategyConfig
) -> dict[str, Any]:
    cfg = payload.model_copy(update={"strategy_id": strategy_id})
    return _paper(request).configure_strategy(cfg).model_dump()


@router.get("/execution-settings")
async def get_execution_settings(request: Request) -> dict[str, Any]:
    s = _paper(request).broker.account.settings
    return {
        "slippage_model": s.slippage_model.value,
        "slippage_points": s.slippage_points,
        "spread_points_fallback": s.spread_points_fallback,
        "commission_per_lot": s.commission_per_lot,
        "execution_delay_ms": s.execution_delay_ms,
        "swap_long_points": s.swap_long_points,
        "swap_short_points": s.swap_short_points,
        "mt5_order_send_isolated": True,
    }


@router.get("/logs")
async def list_paper_logs(
    request: Request, limit: int = Query(default=100, ge=1, le=500)
) -> list[dict[str, Any]]:
    return [lg.model_dump() for lg in _paper(request).broker.logs[:limit]]


@router.get("/connection-status")
async def get_paper_connection_status(request: Request) -> dict[str, Any]:
    eng = _paper(request)
    return {
        "mt5": eng.market_data.mt5.health_check(),
        "engine_status": eng.status.value,
        "mode": eng.mode.value,
        "live_trading_enabled": False,
        "mt5_order_send_isolated": True,
    }
