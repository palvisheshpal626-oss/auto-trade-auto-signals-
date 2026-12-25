"""Phase 01 — Automated tests for canonical identity, freshness SLAs, data quality & snapshot contract."""
from __future__ import annotations

from app.crypto_futures.data_quality import (
    FRESHNESS_SLA_SEC,
    assess_instrument_data_quality,
    build_unified_market_snapshot,
    canonical_instrument_id,
    classify_component_freshness,
    preserve_analytical_direction,
)


def test_canonical_instrument_identity_prevents_cross_provider_collisions():
    fut = canonical_instrument_id("binance_futures_public", "BINANCE", "PERPETUAL", "BTCUSDT")
    spot = canonical_instrument_id("binance_spot_public", "BINANCE", "SPOT", "BTCUSDT")
    mt5 = canonical_instrument_id("mt5", "METAQUOTES", "CFD", "BTCUSD")
    uni = canonical_instrument_id("binance_futures_public", "BINANCE", "PERPETUAL", "币安人生USDT")
    assert len({fut, spot, mt5, uni}) == 4
    assert "币安人生USDT" in uni


def test_freshness_slas_are_data_type_and_timeframe_aware():
    assert FRESHNESS_SLA_SEC["tick"] < FRESHNESS_SLA_SEC["candle_H1"] < FRESHNESS_SLA_SEC["candle_D1"]
    assert classify_component_freshness(45.0, data_type="tick") == "STALE"
    assert classify_component_freshness(10.0, data_type="tick", transport="WS_LIVE") == "LIVE"
    assert classify_component_freshness(10.0, data_type="tick", transport="REST_FALLBACK") == "REST_FALLBACK"
    # 1000s is stale for ticks, but LIVE for H1/D1 candles and funding!
    assert classify_component_freshness(1000.0, data_type="candle", timeframe="H1") == "LIVE"
    assert classify_component_freshness(1000.0, data_type="funding") == "LIVE"
    assert classify_component_freshness(10.0, data_type="tick", market_closed=True) == "MARKET_CLOSED"
    assert classify_component_freshness(None, data_type="tick") == "DATA_UNAVAILABLE"


def test_data_quality_never_claims_win_probability_and_flags_stale():
    dq_ok = assess_instrument_data_quality(
        symbol="BTCUSDT",
        price_age_sec=2.0,
        candle_count=120,
        candle_age_sec=120.0,
        timeframe="M15",
        orderbook_valid=True,
        spread_bps=1.2,
        quote_volume_24h_usd=500_000_000.0,
        has_funding=True,
        has_open_interest=True,
        metadata_valid=True,
        analysis_age_sec=300.0,
    )
    assert dq_ok["overall_status"] == "HIGH_QUALITY"
    assert dq_ok["quality_score"] == 100.0
    assert dq_ok["is_win_probability"] is False

    dq_stale = assess_instrument_data_quality(symbol="WETUSDT", price_age_sec=999.0, candle_count=10, candle_age_sec=9999.0, orderbook_crossed=True)
    assert dq_stale["overall_status"] == "CRITICAL_FAILURE"
    assert "price_stale" in dq_stale["critical_failures"]
    assert "crossed_orderbook" in dq_stale["critical_failures"]


def test_analytical_direction_preserved_when_rejected():
    res = preserve_analytical_direction("SHORT", "REJECTED", "STALE_MARKET_DATA")
    assert res["analytical_direction"] == "SHORT"
    assert res["qualification_status"] == "REJECTED"
    assert res["rejection_reason"] == "STALE_MARKET_DATA"
    assert res["execution_allowed"] is False


def test_unified_market_snapshot_separates_scopes():
    snap = build_unified_market_snapshot(
        scan_cycle_id="cf-test-1",
        provider="binance_futures_public",
        market_type="PERPETUAL",
        eligible_count=517,
        screened_count=517,
        detailed_analyzed_count=413,
        fresh_count=30,
        stale_count=382,
        pending_count=104,
        failed_count=1,
        raw_directional_opinions=23,
        unique_directional_opportunities=15,
        wait_count=48,
        rejected_count=21,
        qualified_count=0,
    )
    assert snap["instrument_scope"]["eligible"] == 517
    assert snap["signal_scope"]["raw_directional_opinions"] == 23
    assert snap["signal_scope"]["unique_directional_opportunities"] == 15
    assert snap["signal_scope"]["qualified_count"] == 0
