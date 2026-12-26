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
    assert s["total_registered_capabilities"] >= 12
    assert s["live_integrated"] >= 7
    assert s["isolated_research_available"] == 5
    assert s["blocked_external_dependency"] == 2
    assert reg["safety_lock"]["execution_allowed"] is False


def test_cross_market_basket_returns_one_authoritative_signal_per_symbol():
    res = evaluate_cross_market_universe()
    assert res["evaluated_count"] == 9
    assert res["safety_lock"]["shadow_mode"] is True
    assert res["safety_lock"]["execution_allowed"] is False
    by_sym = {r["symbol"]: r for r in res["results"]}
    assert by_sym["EURUSD"]["market_type"] == "FOREX"
    assert by_sym["XAUUSD"]["market_type"] == "METALS"
    assert by_sym["BTCUSDT"]["market_type"] == "CRYPTO_FUTURES"
    for r in res["results"]:
        assert r["final_decision"] in ("BUY", "SELL", "WAIT")
        # Never fabricate MT5 live prices when feed absent
        if r["market_type"] in ("FOREX", "METALS") and not r["data_available"]:
            assert r["mark_price"] is None
            assert "never fabricated" in r["blocking_reason"].lower()


def test_single_symbol_resolution_never_fabricates_probability():
    sig = resolve_single_authoritative_signal("XRPUSDT")
    assert sig["symbol"] == "XRPUSDT"
    tp = sig["trade_probability"]
    assert tp["is_validated"] is False
    assert tp["trade_win_prob_pct"] is None
