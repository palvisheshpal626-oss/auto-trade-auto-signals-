"""Tests for InstantOpportunitySearchEngine (qualification-first, 120s wait, pin, skip, max 5)."""
from __future__ import annotations

from app.crypto_futures.instant_opportunity_search import InstantOpportunitySearchEngine


def _cand(symbol: str, state: str, direction: str = "LONG", ev: float | None = None, rr: float = 2.0) -> dict:
    return {
        "symbol": symbol,
        "readiness_state": state,
        "directional_outlook": direction,
        "net_rr": rr,
        "trade_probability": {"expected_net_value_r": ev},
    }


def test_no_qualified_returns_searching_and_zero_fabricated():
    eng = InstantOpportunitySearchEngine(max_wait_seconds=120)
    res = eng.evaluate([_cand("BTCUSDT", "WAIT — ENTRY NOT REACHED"), _cand("ETHUSDT", "WAIT — MARKET DATA STALE")], now_mono=10.0)
    assert res["overall_state"] == "SEARCHING"
    assert res["button_label"] == "SEARCHING FOR READY TRADE"
    assert res["qualified_count"] == 0
    assert res["qualified_opportunities"] == []
    assert res["safety_lock"]["execution_allowed"] is False


def test_qualified_ranked_by_ev_capped_at_five():
    eng = InstantOpportunitySearchEngine()
    cands = [_cand(f"SYM{i}USDT", "READY TO TRADE", "LONG", ev=0.1 * i) for i in range(1, 8)]
    res = eng.evaluate(cands, now_mono=1.0)
    assert res["qualified_count"] == 7
    assert len(res["qualified_opportunities"]) == 5
    assert res["qualified_opportunities"][0]["symbol"] == "SYM7USDT"
    assert res["button_label"] == "TRADE NOW — BUY"


def test_120s_wait_does_not_reset_and_switches_automatically():
    eng = InstantOpportunitySearchEngine(max_wait_seconds=120)
    cands = [
        _cand("XRPUSDT", "RESEARCH ENTRY READY", "SHORT", ev=0.1),
        _cand("SOLUSDT", "RESEARCH ENTRY READY", "SHORT", ev=0.05),
    ]
    r0 = eng.evaluate(cands, now_mono=100.0)
    assert r0["selected_symbol"] == "XRPUSDT"
    assert r0["remaining_wait_seconds"] == 120

    # At +50s: same candidate, countdown MUST NOT reset!
    r50 = eng.evaluate(cands, now_mono=150.0)
    assert r50["selected_symbol"] == "XRPUSDT"
    assert r50["remaining_wait_seconds"] == 70

    # At +125s: expired -> auto-switch to SOLUSDT!
    r125 = eng.evaluate(cands, now_mono=225.0)
    assert r125["switched_reason"] == "MAX_120S_WAIT_EXCEEDED"
    assert r125["selected_symbol"] == "SOLUSDT"
    assert "Hi Vishesh!" in (r125["moti_announcement"] or "")


def test_pin_and_skip_and_active_position_protection():
    eng = InstantOpportunitySearchEngine(max_wait_seconds=120)
    cands = [
        _cand("XRPUSDT", "RESEARCH ENTRY READY", "SHORT", ev=0.1),
        _cand("SOLUSDT", "RESEARCH ENTRY READY", "SHORT", ev=0.05),
    ]
    eng.evaluate(cands, now_mono=10.0)
    eng.pin("XRPUSDT")
    # Pinned chart MUST NOT auto-switch even after 300s!
    r_pin = eng.evaluate(cands, now_mono=310.0)
    assert r_pin["selected_symbol"] == "XRPUSDT"
    assert r_pin["pinned"] is True

    # Manual skip switches immediately
    eng.skip_current()
    r_skip = eng.evaluate(cands, now_mono=311.0)
    assert r_skip["selected_symbol"] == "SOLUSDT"

    # Confirmed active position never interrupted
    r_pos = eng.evaluate(cands, now_mono=312.0, active_position_symbol="ETHUSDT")
    assert r_pos["overall_state"] == "POSITION ACTIVE"
    assert r_pos["selected_symbol"] == "ETHUSDT"
