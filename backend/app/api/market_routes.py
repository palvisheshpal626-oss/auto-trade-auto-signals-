"""M01 Market Data & MT5 REST/WebSocket API Endpoints."""

import asyncio
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status

from app.core.container import ServiceContainer, get_services
from app.market_data.models import SUPPORTED_TIMEFRAMES, InstrumentCategory
from app.market_data.registry import MarketRegistryService

router = APIRouter()
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


# --- MT5 Connection Endpoints ---


@router.get("/api/v1/mt5/status", tags=["MT5"])
async def mt5_status(services: ServicesDep) -> dict[str, Any]:
    """Return current MetaTrader 5 terminal & broker connection state."""
    return services.mt5.health_check()


@router.get("/api/v1/mt5/terminal-info", tags=["MT5"])
async def mt5_terminal_info(services: ServicesDep) -> dict[str, Any]:
    """Return MT5 terminal information and trading permissions."""
    services.mt5.ensure_connected()
    info = services.mt5.get_terminal_info()
    if info is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=services.mt5.last_error or "MT5 terminal info unavailable.",
        )
    return {"terminal": info}


@router.get("/api/v1/mt5/account-info", tags=["MT5"])
async def mt5_account_info(services: ServicesDep) -> dict[str, Any]:
    """Return safe MT5 account information (no passwords/secrets)."""
    services.mt5.ensure_connected()
    acct = services.mt5.get_account_info()
    if acct is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=services.mt5.last_error or "No authorized MT5 broker account session.",
        )
    return {"account": acct}


# --- Market Data M01 Endpoints ---


@router.get("/api/v1/market/timeframes", tags=["Market Data"])
async def list_timeframes() -> dict[str, Any]:
    """Return all 21 supported MT5 timeframes."""
    return {
        "count": len(SUPPORTED_TIMEFRAMES),
        "timeframes": [tf.model_dump(mode="json") for tf in SUPPORTED_TIMEFRAMES.values()],
    }


@router.get("/api/v1/market/registry", tags=["Market Data"])
async def get_market_registry(
    services: ServicesDep,
    search: str | None = None,
    category: str | None = None,
    broker: str | None = None,
    exchange: str | None = None,
    executable_only: bool = False,
    refresh: bool = False,
    limit: int = Query(default=100, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Centralized authoritative market registry across MT5 broker & external exchanges."""
    reg_svc: MarketRegistryService | None = getattr(services.market_data, "_registry_service", None)
    if reg_svc is None:
        reg_svc = MarketRegistryService(
            market_data=services.market_data,
            data_intelligence=getattr(services, "data_intelligence", None),
            mt5=services.mt5,
            exchange_execution=getattr(services, "exchange_execution", None),
        )
        setattr(services.market_data, "_registry_service", reg_svc)
    elif reg_svc.exchange_execution is None and getattr(services, "exchange_execution", None) is not None:
        reg_svc.exchange_execution = services.exchange_execution

    all_items, meta = await reg_svc.build_registry(refresh=refresh)

    category_counts: dict[str, int] = {}
    brokers_set: set[str] = set()
    exchanges_set: set[str] = set()
    for it in all_items:
        c = it.market_category.value
        category_counts[c] = category_counts.get(c, 0) + 1
        if it.broker:
            brokers_set.add(it.broker)
        if it.exchange:
            exchanges_set.add(it.exchange)

    filtered = reg_svc.filter_items(
        all_items,
        search=search,
        category=category,
        broker=broker,
        exchange=exchange,
        executable_only=executable_only,
    )
    page = filtered[offset : offset + limit]
    return {
        "total": len(filtered),
        "registry_total": len(all_items),
        "limit": limit,
        "offset": offset,
        "freshness_utc": meta["freshness_utc"],
        "mt5_connected": meta["mt5_connected"],
        "broker_name": meta["broker_name"],
        "stale_warning": meta["stale_warning"],
        "added_count": meta["added_count"],
        "removed_count": meta["removed_count"],
        "categories": category_counts,
        "brokers": sorted(brokers_set),
        "exchanges": sorted(exchanges_set),
        "instruments": [it.model_dump(mode="json") for it in page],
    }


@router.get("/api/v1/market/symbols", tags=["Market Data"])
async def list_symbols(
    services: ServicesDep,
    category: InstrumentCategory | None = None,
    include_hidden: bool = True,
    search: str | None = None,
    refresh: bool = False,
    limit: int = Query(default=200, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Discover and filter broker-supported symbols."""
    all_syms = await services.market_data.discover_symbols(
        include_hidden=include_hidden,
        category=category,
        search=search,
        refresh=refresh,
    )
    page = all_syms[offset : offset + limit]
    return {
        "total": len(all_syms),
        "limit": limit,
        "offset": offset,
        "symbols": [s.model_dump(mode="json") for s in page],
    }


@router.get("/api/v1/market/symbols/{symbol}", tags=["Market Data"])
async def get_symbol_detail(symbol: str, services: ServicesDep) -> dict[str, Any]:
    """Return detailed specification for a single broker symbol."""
    sym = services.market_data.symbols.get_symbol(symbol)
    if sym is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Symbol '{symbol}' not found or MT5 broker session unavailable.",
        )
    return {"symbol": sym.model_dump(mode="json")}


@router.get("/api/v1/market/tick/{symbol}", tags=["Market Data"])
async def get_latest_tick(
    symbol: str,
    services: ServicesDep,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Return latest normalized tick strictly from the resolved provider."""
    from app.market_data.provider_resolver import ProviderDataError, resolve_tick_async

    try:
        return await resolve_tick_async(
            services, symbol, provider=provider, market=market
        )
    except ProviderDataError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_detail(),
        ) from exc


@router.get("/api/v1/market/ticks/{symbol}", tags=["Market Data"])
async def get_historical_ticks(
    symbol: str,
    services: ServicesDep,
    date_from: datetime,
    date_to: datetime | None = None,
    count: int = Query(default=500, ge=1, le=5000),
) -> dict[str, Any]:
    """Return historical normalized ticks with validation summary."""
    if date_to is not None and date_from >= date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="date_from must be strictly earlier than date_to.",
        )
    valid, rejected = services.market_data.fetch_historical_ticks(
        broker_symbol=symbol,
        date_from=date_from,
        date_to=date_to,
        count=count,
    )
    return {
        "symbol": symbol,
        "valid_count": len(valid),
        "rejected_count": len(rejected),
        "ticks": [t.model_dump(mode="json") for t in valid],
        "rejected": [t.model_dump(mode="json") for t in rejected[:50]],
    }


@router.get("/api/v1/market/candles/{symbol}", tags=["Market Data"])
async def get_candles(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=200, ge=1, le=5000),
    start_pos: int = Query(default=0, ge=0),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Return normalized OHLC candles strictly from MT5 broker or resolved external provider."""
    from app.market_data.provider_resolver import ProviderDataError, resolve_candles_async

    if (date_from is not None) != (date_to is not None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide both date_from and date_to, or omit both to query by count.",
        )
    if date_from is not None and date_to is not None and date_from >= date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="date_from must be strictly earlier than date_to.",
        )

    try:
        res = await resolve_candles_async(
            services,
            symbol,
            timeframe,
            count=count,
            start_pos=start_pos,
            date_from=date_from,
            date_to=date_to,
            provider=provider,
            market=market,
        )
    except ProviderDataError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_detail(),
        ) from exc

    candles = res["candles"]
    rejected = res["rejected"]
    return {
        "symbol": res["symbol"],
        "original_symbol": res["original_symbol"],
        "timeframe": res["timeframe"],
        "provider": res["provider"],
        "provider_label": res["provider_label"],
        "market": res["market"],
        "volume_type": res["volume_type"],
        "data_state": res["data_state"],
        "latest_timestamp_utc": res["latest_timestamp_utc"],
        "freshness_seconds": res["freshness_seconds"],
        "execution_eligible": res["execution_eligible"],
        "valid_count": res["valid_count"],
        "rejected_count": res["rejected_count"],
        "gaps": res["gaps"],
        "error": res["error"],
        "candles": [c.model_dump(mode="json") for c in candles],
        "rejected": [c.model_dump(mode="json") for c in rejected],
    }


@router.get("/api/v1/market/dom/{symbol}", tags=["Market Data"])
async def get_dom(symbol: str, services: ServicesDep) -> dict[str, Any]:
    """Return broker Market Depth (DOM) snapshot or explicit UNAVAILABLE status."""
    dom = services.market_data.fetch_dom(symbol)
    return {"dom": dom.model_dump(mode="json")}


@router.get("/api/v1/market/data-health", tags=["Market Data"])
async def get_market_data_health(services: ServicesDep) -> dict[str, Any]:
    """Return M01 operational metrics, data quality counters, and storage health."""
    return await services.market_data.get_data_health()


# --- Real-Time WebSocket Stream ---


@router.websocket("/ws/market-data")
async def ws_market_data(
    websocket: WebSocket,
    symbols: str = "EURUSD",
    provider: str | None = None,
) -> None:
    """Stream normalized live ticks routed strictly by provider (MT5 or Binance Spot WS)."""
    from datetime import UTC, datetime

    await websocket.accept()
    services: ServiceContainer = websocket.app.state.services
    watched = {s.strip().upper() for s in symbols.split(",") if s.strip()}
    if not watched:
        watched = {"EURUSD"}

    prov_req = (provider or "").strip().lower()
    if not prov_req:
        try:
            from app.market_data.provider_resolver import resolve_instrument_provider

            first = sorted(watched)[0]
            prov_req, _m, _o, _e = resolve_instrument_provider(services, first)
        except Exception:
            prov_req = "mt5_broker_terminal"

    if prov_req == "binance_spot_public":
        di = getattr(services, "data_intelligence", None)
        mm = getattr(di, "multi_market", None) if di is not None else None
        ws_state = str(getattr(mm, "_ws_status", "DISCONNECTED")) if mm is not None else "DISCONNECTED"
        await websocket.send_json(
            {
                "type": "subscribed",
                "provider": prov_req,
                "transport": "WS" if ws_state == "CONNECTED" else "REST_FALLBACK",
                "upstream_ws_status": ws_state,
                "symbols": sorted(watched),
            }
        )
        last_evt_ms: dict[str, int] = {}
        try:
            while True:
                emitted = False
                if mm is not None:
                    prices = getattr(mm, "_ws_prices", {})
                    for sym in sorted(watched):
                        item = prices.get(sym)
                        if not isinstance(item, dict):
                            continue
                        evt_ms = int(item.get("event_time_ms") or 0)
                        if evt_ms > 0 and evt_ms != last_evt_ms.get(sym, -1):
                            last_evt_ms[sym] = evt_ms
                            close_px = float(item.get("close") or 0.0)
                            if close_px > 0:
                                ev_iso = datetime.fromtimestamp(evt_ms / 1000.0, tz=UTC).isoformat()
                                await websocket.send_json(
                                    {
                                        "type": "tick",
                                        "provider": "binance_spot_public",
                                        "transport": "WS",
                                        "symbol": sym,
                                        "bid": close_px,
                                        "ask": close_px,
                                        "last": close_px,
                                        "volume": float(item.get("volume") or 0.0),
                                        "timestamp_utc": ev_iso,
                                        "event_time_ms": evt_ms,
                                    }
                                )
                                emitted = True
                if not emitted:
                    ws_state = str(getattr(mm, "_ws_status", "DISCONNECTED")) if mm is not None else "DISCONNECTED"
                    await websocket.send_json(
                        {
                            "type": "heartbeat",
                            "provider": prov_req,
                            "upstream_ws_status": ws_state,
                            "symbols_streaming": [s for s in sorted(watched) if mm and s in getattr(mm, "_ws_prices", {})],
                        }
                    )
                await asyncio.sleep(1.0)
        except WebSocketDisconnect:
            return

    if prov_req in ("binance_futures_public", "biquote_market_data"):
        await websocket.send_json(
            {
                "type": "subscribed",
                "provider": prov_req,
                "transport": "REST_FALLBACK",
                "upstream_ws_status": "REST_FALLBACK",
                "symbols": sorted(watched),
            }
        )
        try:
            while True:
                await asyncio.sleep(5.0)
                await websocket.send_json(
                    {
                        "type": "heartbeat",
                        "provider": prov_req,
                        "transport": "REST_FALLBACK",
                        "upstream_ws_status": "REST_FALLBACK",
                    }
                )
        except WebSocketDisconnect:
            return

    raw_watched = {s.strip() for s in symbols.split(",") if s.strip()} or {"EURUSD"}
    sub_id, queue = services.market_data.register_subscriber(raw_watched)
    try:
        await websocket.send_json(
            {
                "type": "subscribed",
                "provider": "mt5_broker_terminal",
                "transport": "WS",
                "symbols": sorted(raw_watched),
            }
        )
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=5.0)
                if isinstance(event, dict) and "provider" not in event:
                    event = {**event, "provider": "mt5_broker_terminal", "transport": "WS"}
                await websocket.send_json(event)
            except TimeoutError:
                await websocket.send_json({"type": "heartbeat", "provider": "mt5_broker_terminal"})
    except WebSocketDisconnect:
        pass
    finally:
        services.market_data.unregister_subscriber(sub_id)
