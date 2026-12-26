"""Authoritative API routes for Universal Multi-Market Trading Intelligence & Capability Registry."""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.core.universal_intelligence_engine import (
    evaluate_cross_market_universe,
    get_capability_registry,
    resolve_single_authoritative_signal,
)

router = APIRouter(prefix="/api/v1/universal", tags=["Universal Trading Intelligence"])


@router.get("/capabilities")
def get_universal_capabilities():
    """Return the centralized, disk-verified capability utilization registry."""
    return get_capability_registry()


@router.get("/signals")
def get_universal_signals(symbols: str | None = Query(default=None, description="Optional comma-separated symbols")):
    """Return ONE authoritative BUY/SELL/WAIT decision per instrument across markets."""
    sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()] if symbols else None
    return evaluate_cross_market_universe(sym_list)


@router.get("/signal/{symbol}")
def get_universal_signal(symbol: str):
    """Return the single authoritative decision & checklist for one instrument."""
    return resolve_single_authoritative_signal(symbol)


@router.get("/ready-opportunities")
def get_ready_opportunities():
    """Return qualification-first top opportunities (max 5) & 120s foreground wait state."""
    from app.crypto_futures.instant_opportunity_search import GLOBAL_SEARCH_ENGINE

    return GLOBAL_SEARCH_ENGINE.evaluate()


@router.post("/ready-opportunities/skip")
def post_skip_opportunity():
    """Immediately skip the current foreground candidate ('Find Another Opportunity')."""
    from app.crypto_futures.instant_opportunity_search import GLOBAL_SEARCH_ENGINE

    GLOBAL_SEARCH_ENGINE.skip_current()
    return GLOBAL_SEARCH_ENGINE.evaluate()


@router.post("/ready-opportunities/pin")
def post_pin_opportunity(symbol: str | None = Query(default=None)):
    """Manually pin/unpin a chart so auto-switching never moves away from it."""
    from app.crypto_futures.instant_opportunity_search import GLOBAL_SEARCH_ENGINE

    return GLOBAL_SEARCH_ENGINE.pin(symbol)
