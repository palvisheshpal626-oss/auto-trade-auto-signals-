"""Tests for Universal Multi-Market Trading Intelligence Engine & Centralized Capability Registry."""
from __future__ import annotations

from app.core.universal_intelligence_engine import (
    evaluate_cross_market_universe,
    get_capability_registry,
    resolve_single_authoritative_signal,
)


def test_capability_registry_is_disk_verified_and_honest():
    reg = get_capability_registry()
    s = reg["summary"]
    assert s["total_registered_capabilities"] > 100
    assert s["live_integrated"] >= 7
    assert s["isolated_research_available"] == 5
    assert s["blocked_external_dependency"] == 2
    assert s["discovered_modules_registered"] > 80
    assert reg["safety_lock"]["execution_allowed"] is False


def test_cross_market_basket_returns_one_authoritative_signal_per_symbol():
    res = evaluate_cross_market_universe()
    assert res["total_discovered_universe"] > 100
    assert res["evaluated_count"] > 100
    assert res["safety_lock"]["shadow_mode"] is True
    assert res["safety_lock"]["execution_allowed"] is False
    fx_check = resolve_single_authoritative_signal("EURUSD")
    assert fx_check["market_type"] == "FOREX"
    assert fx_check["readiness_state"] in ("MARKET CLOSED", "DATA UNAVAILABLE")
    xau_check = resolve_single_authoritative_signal("XAUUSD")
    assert xau_check["market_type"] == "METALS"
    btc_check = resolve_single_authoritative_signal("BTCUSDT")
    assert btc_check["market_type"] == "CRYPTO_FUTURES"
    assert btc_check["final_decision"] in ("BUY", "SELL", "WAIT")


def test_single_symbol_resolution_never_fabricates_probability():
    sig = resolve_single_authoritative_signal("XRPUSDT")
    assert sig["symbol"] == "XRPUSDT"
    tp = sig["trade_probability"]
    assert tp["is_validated"] is False
    assert tp["trade_win_prob_pct"] is None
