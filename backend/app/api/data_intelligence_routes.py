"""FastAPI routes for the Multi-Source Market Data Intelligence Engine."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.core.container import ServiceContainer, get_services

ServicesDep = Annotated[ServiceContainer, Depends(get_services)]

router = APIRouter(prefix="/api/v1/data-intelligence", tags=["Data Intelligence"])


class ReviewDecisionPayload(BaseModel):
    decision: str  # APPROVED | REJECTED


@router.get("/overview")
async def get_data_intelligence_overview(services: ServicesDep) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    return services.data_intelligence.get_dashboard_summary()


@router.post("/probe-all")
async def probe_all_providers(services: ServicesDep) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    providers = await services.data_intelligence.probe_all()
    return {"count": len(providers), "providers": providers}


@router.post("/probe/{provider_id}")
async def probe_one_provider(provider_id: str, services: ServicesDep) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    res = await services.data_intelligence.probe_provider(provider_id)
    if res is None:
        raise HTTPException(status_code=404, detail=f"Provider '{provider_id}' not found")
    return res


@router.get("/fusion/crypto-quote")
async def get_fused_crypto_quote(
    services: ServicesDep,
    symbol: str = Query(default="BTCUSDT"),
) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    return await services.data_intelligence.fetch_fused_crypto_quote(symbol)


@router.post("/research/github")
async def run_github_research(services: ServicesDep) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    return await services.data_intelligence.research.run_github_discovery()


@router.post("/reviews/{review_id}")
async def decide_review_item(
    review_id: str, payload: ReviewDecisionPayload, services: ServicesDep
) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    item = services.data_intelligence.research.decide_review(review_id, payload.decision)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Review item '{review_id}' not found")
    return item.model_dump(mode="json")


# --- Multi-Market Intelligence Endpoints (Crypto Spot/Futures, Forex, Calendar, Ranking) ---


@router.get("/multi-market/overview")
async def get_multi_market_overview(services: ServicesDep) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    return services.data_intelligence.multi_market.get_overview()


@router.post("/multi-market/refresh")
async def refresh_multi_market(services: ServicesDep) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    return await services.data_intelligence.multi_market.run_full_refresh()


@router.get("/multi-market/scanner")
async def list_multi_market_scanner(
    services: ServicesDep,
    group: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=120, ge=1, le=500),
) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    items = services.data_intelligence.multi_market.list_scanner_items(
        group=group, search=search, limit=limit
    )
    return {
        "count": len(items),
        "groups": [g.model_dump(mode="json") for g in services.data_intelligence.multi_market.group_states.values()],
        "items": items,
    }


@router.get("/multi-market/instruments")
async def list_multi_market_instruments(
    services: ServicesDep,
    group: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=150, ge=1, le=2000),
) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    mm = services.data_intelligence.multi_market
    groups = [group.upper()] if group and group.upper() in mm.instruments else list(mm.instruments.keys())
    rows: list[dict[str, Any]] = []
    for g in groups:
        rows.extend(mm.instruments.get(g, []))
    if search:
        q = search.strip().upper()
        rows = [r for r in rows if q in str(r.get("original_symbol", "")).upper() or q in str(r.get("description", "")).upper()]
    return {"total": len(rows), "items": rows[:limit]}


@router.get("/multi-market/analyze/{symbol}")
async def analyze_multi_market_symbol(
    symbol: str,
    services: ServicesDep,
    market: str = Query(default="AUTO"),
) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    return await services.data_intelligence.multi_market.analyze_symbol_mtf(symbol, market=market.upper())


@router.get("/multi-market/crypto/{symbol}")
async def get_crypto_intelligence(symbol: str, services: ServicesDep) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    return await services.data_intelligence.multi_market.analyze_crypto_intel(symbol)


@router.get("/multi-market/forex")
async def get_forex_intelligence(services: ServicesDep) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    return services.data_intelligence.multi_market.compute_forex_intelligence()


@router.get("/multi-market/opportunities")
async def get_multi_market_opportunities(services: ServicesDep) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    opps = services.data_intelligence.multi_market.ranked_opportunities
    return {"count": len(opps), "opportunities": opps}


@router.get("/multi-market/provider-health")
async def get_multi_market_provider_health(services: ServicesDep) -> dict[str, Any]:
    if services.data_intelligence is None:
        raise HTTPException(status_code=503, detail="DataIntelligenceEngine not initialized")
    mm = services.data_intelligence.multi_market
    sources = services.data_intelligence._all_sources()
    return {
        "providers": [s.model_dump(mode="json") for s in sources],
        "websocket": {
            "binance_spot_status": mm._ws_status,
            "binance_spot_symbols_streaming": len(mm._ws_prices),
            "binance_spot_last_msg_utc": mm._ws_last_msg_utc,
            "binance_futures_status": "REST_FALLBACK",
            "biquote_signalr_available": True,
        },
    }
