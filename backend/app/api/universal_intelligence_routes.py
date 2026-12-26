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
