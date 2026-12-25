"""FastAPI routes for Multi-Venue Exchange Execution (Binance Spot & USD-M Futures).

All orders pass through M18 Risk Firewall. Secrets are never logged or returned.
Real-money LIVE trading remains locked OFF by default.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.execution.exchange_models import (
    ExchangeEnvironment,
    ExchangeOrderRequest,
    ExchangeVenue,
)
from app.execution.exchange_orchestrator import ExchangeExecutionOrchestrator

router = APIRouter(prefix="/api/v1/exchange", tags=["Exchange Execution"])


def _orch(request: Request) -> ExchangeExecutionOrchestrator:
    orch = getattr(request.app.state.services, "exchange_execution", None)
    if orch is None:
        raise HTTPException(status_code=503, detail="ExchangeExecutionOrchestrator not initialized.")
    return orch


def _venue(orch: ExchangeExecutionOrchestrator, venue_str: str) -> ExchangeVenue:
    try:
        return orch.parse_venue(venue_str)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class SaveCredentialsPayload(BaseModel):
    api_key: str = Field(min_length=8)
    api_secret: str = Field(min_length=8)
    environment: ExchangeEnvironment = ExchangeEnvironment.TESTNET


class VerifyPayload(BaseModel):
    test_symbol: str = "BTCUSDT"


class SyncPayload(BaseModel):
    symbols: list[str] = Field(default_factory=lambda: ["BTCUSDT", "ETHUSDT"])


class ExchangeOrderSubmitPayload(BaseModel):
    symbol: str
    side: str
    order_type: str = "MARKET"
    quantity: float = Field(gt=0.0)
    price: float | None = Field(default=None, gt=0.0)
    stop_price: float | None = Field(default=None, gt=0.0)
    stop_loss: float | None = Field(default=None, gt=0.0)
    take_profit: float | None = Field(default=None, gt=0.0)
    time_in_force: str = "GTC"
    reduce_only: bool = False
    close_position: bool = False
    client_order_id: str | None = None
    strategy_id: str = "MANUAL_EXCHANGE"
    timeframe: str = "M15"
    test_only: bool = True
    confirm: bool = False
    allow_live: bool = False


@router.get("/providers")
async def get_provider_capabilities(request: Request) -> dict[str, Any]:
    services = request.app.state.services
    orch = _orch(request)
    matrix = orch.get_provider_capability_matrix(
        mt5_svc=getattr(services, "mt5", None),
        exec_engine=getattr(services, "execution", None),
    )
    return {"providers": matrix}


@router.get("/{venue}/status")
async def get_exchange_status(venue: str, request: Request) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    return orch.get_venue_status(v).model_dump(mode="json")


@router.post("/{venue}/credentials")
async def save_exchange_credentials(
    venue: str, payload: SaveCredentialsPayload, request: Request
) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    try:
        res = await orch.save_credentials(
            v,
            api_key=payload.api_key,
            api_secret=payload.api_secret,
            environment=payload.environment,
        )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/{venue}/credentials")
async def delete_exchange_credentials(venue: str, request: Request) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    deleted = await orch.delete_credentials(v)
    return {"venue": v.value, "deleted": deleted}


@router.post("/{venue}/verify")
async def verify_exchange_venue(
    venue: str, request: Request, payload: VerifyPayload | None = None
) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    sym = payload.test_symbol if payload else "BTCUSDT"
    st = await orch.verify_venue(v, test_symbol=sym)
    return st.model_dump(mode="json")


@router.get("/{venue}/account")
async def get_exchange_account(venue: str, request: Request) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    acct = await orch.adapter(v).fetch_account()
    return acct.model_dump(mode="json")


@router.get("/{venue}/symbol-rules/{symbol}")
async def get_exchange_symbol_rules(venue: str, symbol: str, request: Request) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    try:
        rules = await orch.adapter(v).fetch_symbol_rules(symbol)
        return rules.model_dump(mode="json")
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{venue}/orders")
async def list_exchange_orders(
    venue: str, request: Request, limit: int = Query(default=100, ge=1, le=500)
) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    rows = orch.store.list_orders(v, limit=limit)
    return {"venue": v.value, "count": len(rows), "orders": [r.model_dump(mode="json") for r in rows]}


@router.get("/{venue}/open-orders")
async def list_exchange_open_orders(
    venue: str, request: Request, symbol: str | None = None
) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    ad = orch.adapter(v)
    if not ad.credentials().configured:
        return {"venue": v.value, "configured": False, "count": 0, "orders": []}
    try:
        rows = await ad.fetch_open_orders(symbol=symbol)
        return {"venue": v.value, "configured": True, "count": len(rows), "orders": [r.model_dump(mode="json") for r in rows]}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/{venue}/positions")
async def list_exchange_positions(venue: str, request: Request) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    if v != ExchangeVenue.BINANCE_FUTURES:
        return {"venue": v.value, "count": 0, "positions": [], "note": "Spot uses balances instead of leveraged positions."}
    ad = orch.futures
    if not ad.credentials().configured:
        return {"venue": v.value, "configured": False, "count": 0, "positions": []}
    try:
        rows = await ad.fetch_positions()
        return {"venue": v.value, "configured": True, "count": len(rows), "positions": [r.model_dump(mode="json") for r in rows]}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/{venue}/trades")
async def list_exchange_trades(
    venue: str,
    request: Request,
    symbol: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    rows = orch.store.list_trades(v, limit=limit)
    if symbol:
        rows = [r for r in rows if r.symbol == symbol.upper()]
    return {"venue": v.value, "count": len(rows), "trades": [r.model_dump(mode="json") for r in rows]}


@router.get("/{venue}/income")
async def list_exchange_income(
    venue: str,
    request: Request,
    income_type: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    if v != ExchangeVenue.BINANCE_FUTURES:
        return {"venue": v.value, "count": 0, "income": [], "note": "Funding/income endpoint applies to Futures only."}
    if not orch.futures.credentials().configured:
        return {"venue": v.value, "configured": False, "count": 0, "income": []}
    try:
        rows = await orch.futures.fetch_income(income_type=income_type, limit=limit)
        return {"venue": v.value, "configured": True, "count": len(rows), "income": rows}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/{venue}/sync")
async def sync_exchange_venue(
    venue: str, request: Request, payload: SyncPayload | None = None
) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    return await orch.sync_venue(v, symbols=payload.symbols if payload else None)


@router.post("/{venue}/orders")
async def submit_exchange_order(
    venue: str, payload: ExchangeOrderSubmitPayload, request: Request
) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    req = ExchangeOrderRequest(venue=v, **payload.model_dump())
    return await orch.submit_order(req)


@router.delete("/{venue}/orders/{symbol}/{order_id}")
async def cancel_exchange_order(
    venue: str, symbol: str, order_id: str, request: Request
) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    return await orch.cancel_order(v, symbol=symbol, order_id=order_id)


@router.post("/{venue}/reconcile")
async def reconcile_exchange_venue(venue: str, request: Request) -> dict[str, Any]:
    orch = _orch(request)
    v = _venue(orch, venue)
    rec = await orch.reconcile_venue(v)
    return rec.model_dump(mode="json")
