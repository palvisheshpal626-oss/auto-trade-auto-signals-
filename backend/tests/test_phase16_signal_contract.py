"""Phase 16 deterministic tests — unified clear BUY/SELL/WAIT signal contract."""
from __future__ import annotations

from app.crypto_futures.signal_contract import (
    SIGNAL_CONTRACT_VERSION,
    build_unified_signal_view,
    summarize_signal_counts,
    validate_chart_geometry,
)


def test_phase16_rejected_direction_preserved_and_null_not_zero():
    s = build_unified_signal_view(
        signal_id="sig-1", symbol="ETHUSDT", raw_direction="LONG",
        reference_price=2000.0, stop_loss=1950.0, take_profit_1=2100.0,
        calibrated_win_probability=None, calibration_status="INSUFFICIENT_SAMPLES",
        qualification_status="REJECTED", rejection_reasons=["CALIBRATION_UNAVAILABLE"],
    )
    assert s["contract_version"] == SIGNAL_CONTRACT_VERSION
    assert s["analytical_direction"] == "BUY"
    assert s["market_bias"] == "BULLISH"
    assert s["qualification_status"] == "REJECTED"
    assert s["display_badge"] == "BUY — REJECTED"
    assert s["calibrated_win_probability"] is None
    assert s["execution_capability"] == "SHADOW_ONLY"
    assert s["execution_allowed"] is False


def test_phase16_invalid_geometry_blocks_qualification():
    assert validate_chart_geometry("BUY", 100.0, 105.0, 110.0) == "INVALID_TRADE_PLAN"
    assert validate_chart_geometry("SELL", 100.0, 95.0, 90.0) == "INVALID_TRADE_PLAN"
    s = build_unified_signal_view(
        signal_id="sig-2", symbol="BTCUSDT", raw_direction="SHORT",
        reference_price=50000.0, stop_loss=49000.0, take_profit_1=48000.0,
        qualification_status="QUALIFIED",
    )
    assert s["analytical_direction"] == "SELL"
    assert s["chart_geometry_status"] == "INVALID_TRADE_PLAN"
    assert s["qualification_status"] == "REJECTED"
    assert "INVALID_TRADE_PLAN" in s["rejection_reasons"]


def test_phase16_summary_counts_reconcile():
    items = [
        build_unified_signal_view(signal_id="1", symbol="BTCUSDT", raw_direction="LONG", qualification_status="REJECTED"),
        build_unified_signal_view(signal_id="2", symbol="ETHUSDT", raw_direction="SHORT", qualification_status="REJECTED"),
        build_unified_signal_view(signal_id="3", symbol="SOLUSDT", raw_direction="WAIT", data_quality="VALID"),
        build_unified_signal_view(signal_id="4", symbol="BNBUSDT", raw_direction="WAIT", data_quality="STALE_DATA"),
    ]
    cnt = summarize_signal_counts(items)
    assert cnt["total"] == 4
    assert cnt["buy_candidates"] + cnt["sell_candidates"] + cnt["wait_candidates"] == cnt["total"]
    assert cnt["buy_candidates"] == 1 and cnt["sell_candidates"] == 1 and cnt["wait_candidates"] == 2
    assert items[3]["display_badge"] == "WAIT — DATA UNAVAILABLE"
