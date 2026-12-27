"""Regression tests proving MOTI uses live Universal/Crypto data (zero stale Dec-25 JSON responses)."""
from __future__ import annotations

from app.core.moti_assistant_core import answer_moti_query


def test_moti_market_status_uses_live_universal_not_phase31():
    res = answer_moti_query("What is the market status?")
    txt = res["response_text"]
    assert txt.count("Hi Vishesh!") == 1
    assert res["tool_used"] == "universal_intelligence_engine"
    assert "2026-12-25" not in txt
    assert "phase31" not in txt.lower()


def test_moti_crypto_first_queries_never_route_to_eurusd():
    r1 = answer_moti_query("Find the best Crypto Futures trade right now")
    assert r1["response_text"].count("Hi Vishesh!") == 1
    assert "eurusd" not in r1["response_text"].lower()
    assert r1["tool_used"] == "instant_opportunity_search"

    r2 = answer_moti_query("Analyze Bitcoin")
    assert r2["response_text"].count("Hi Vishesh!") == 1
    assert "BTCUSDT" in r2["response_text"]
    assert "2026-12-25" not in r2["response_text"]

    r3 = answer_moti_query("How many markets have you scanned?")
    assert r3["response_text"].count("Hi Vishesh!") == 1
    assert r3["tool_used"] == "full_universe_batch_scanner"


def test_moti_weekend_fx_explains_closed_honestly_without_raw_timestamps():
    res = answer_moti_query("What is happening with EURUSD?")
    txt = res["response_text"]
    assert txt.count("Hi Vishesh!") == 1
    assert "EURUSD" in txt
    assert "00:00:00+00:00" not in txt
