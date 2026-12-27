"""Tests proving HighProbabilityOpportunityHunter NEVER fabricates 80%+ signals."""
from __future__ import annotations

from app.crypto_futures.high_probability_hunter import (
    TIER_60,
    TIER_70,
    TIER_80,
    TIER_LT60,
    TIER_UNAVAIL,
    classify_probability_tier,
    hunt_high_probability_opportunities,
)


def test_experimental_or_unvalidated_never_enters_80_plus_tier():
    # Even if experimental estimate were 95%, unvalidated MUST be UNAVAILABLE!
    fake_exp = {"is_validated": False, "trade_win_prob_pct": None, "experimental_win_prob_pct": 95.0}
    assert classify_probability_tier(fake_exp) == TIER_UNAVAIL


def test_validated_tiers_classify_accurately():
    assert classify_probability_tier({"is_validated": True, "trade_win_prob_pct": 82.5}) == TIER_80
    assert classify_probability_tier({"is_validated": True, "trade_win_prob_pct": 74.0}) == TIER_70
    assert classify_probability_tier({"is_validated": True, "trade_win_prob_pct": 63.2}) == TIER_60
    assert classify_probability_tier({"is_validated": True, "trade_win_prob_pct": 51.0}) == TIER_LT60


def test_hunt_full_universe_is_honest():
    res = hunt_high_probability_opportunities(category="ALL MARKETS")
    assert res["markets_scanned"] > 100
    assert res["tier_counts"][TIER_80] == 0  # Honest: zero certified 80%+ right now!
    assert "Hi Vishesh!" in res["moti_summary"]
    assert res["safety_lock"]["execution_allowed"] is False
