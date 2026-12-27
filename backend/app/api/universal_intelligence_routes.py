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


@router.get("/full-scan/status")
def get_full_scan_status_route():
    from app.crypto_futures.full_universe_batch_scanner import get_full_scan_status

    return get_full_scan_status()


@router.post("/full-scan/start")
def post_full_scan_start(
    category: str = Query(default="ALL MARKETS"),
    batch_size: int = Query(default=100),
    duration_mode: str = Query(default="UNLIMITED"),
    restart: bool = Query(default=False),
):
    from app.crypto_futures.full_universe_batch_scanner import start_full_scan

    return start_full_scan(category=category, batch_size=batch_size, duration_mode=duration_mode, restart=restart)


@router.post("/full-scan/step")
def post_full_scan_step():
    from app.crypto_futures.full_universe_batch_scanner import run_next_batch

    return run_next_batch()


@router.post("/full-scan/pause")
def post_full_scan_pause():
    from app.crypto_futures.full_universe_batch_scanner import set_scan_status

    return set_scan_status("PAUSED")


@router.post("/full-scan/resume")
def post_full_scan_resume():
    from app.crypto_futures.full_universe_batch_scanner import set_scan_status

    return set_scan_status("RUNNING")


@router.post("/full-scan/stop")
def post_full_scan_stop():
    from app.crypto_futures.full_universe_batch_scanner import set_scan_status

    return set_scan_status("STOPPED")


@router.get("/high-probability")
def get_high_probability_opportunities(category: str = Query(default="ALL MARKETS")):
    """Return honest probability-tiered opportunities across the full eligible universe."""
    from app.crypto_futures.high_probability_hunter import hunt_high_probability_opportunities

    return hunt_high_probability_opportunities(category=category)


@router.post("/multi-exchange-discovery")
def post_multi_exchange_discovery(persist: bool = Query(default=True)):
    """Discover genuine public crypto instruments across Binance/Bybit/OKX/Bitget/Gate/KuCoin/Hyperliquid/MEXC."""
    from app.crypto_futures.multi_exchange_crypto_discovery import discover_multi_exchange_crypto

    return discover_multi_exchange_crypto(persist=persist)


@router.post("/multi-exchange-tickers")
def post_multi_exchange_tickers(persist: bool = Query(default=True)):
    """Pull live venue-specific bulk tickers across all 7 futures exchanges (zero cross-exchange substitution)."""
    from app.crypto_futures.multi_exchange_bulk_tickers import sweep_multi_exchange_bulk_tickers

    return sweep_multi_exchange_bulk_tickers(persist=persist)


@router.post("/multi-exchange-ohlcv-probe")
def post_multi_exchange_ohlcv_probe(persist: bool = Query(default=True)):
    """Fetch live H1 OHLCV candles & compute causal Stage B features across all 6 non-Binance futures exchanges."""
    from app.crypto_futures.multi_exchange_ohlcv_adapter import run_multi_exchange_stage_b_probe

    return run_multi_exchange_stage_b_probe(persist=persist)


@router.post("/deribit-options")
def post_deribit_options(persist: bool = Query(default=True)):
    """Fetch live Deribit BTC/ETH options chains & compute independent Black-Scholes Greeks."""
    from app.crypto_futures.deribit_options_feed import fetch_and_analyze_deribit_options

    return fetch_and_analyze_deribit_options(persist=persist)


@router.post("/stage-b/run")
def post_run_stage_b_analysis(timeframe: str = Query(default="H1")):
    """Run causal technical + 4-strategy competition across ALL contracts with persisted venue candles."""
    from app.crypto_futures.multi_exchange_stage_b_analyzer import run_multi_exchange_stage_b_analysis

    return run_multi_exchange_stage_b_analysis(timeframe=timeframe)


@router.get("/stage-b/signals")
def get_stage_b_signals(
    limit: int = Query(default=20, ge=1, le=200),
    direction: str | None = Query(default=None, description="BUY | SELL | WAIT"),
    timeframe: str = Query(default="H1"),
    crypto_only: bool = Query(default=True, description="Exclude TradFi equity/ETF/commodity perps"),
):
    """Return top ranked multi-exchange research BUY/SELL signals with SL/TP1/TP2 and net R:R >= 1.80."""
    from app.crypto_futures.multi_exchange_stage_b_analyzer import get_top_multi_exchange_signals

    return get_top_multi_exchange_signals(
        limit=limit, direction=direction, timeframe=timeframe, crypto_only=crypto_only
    )
