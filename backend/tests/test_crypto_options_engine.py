"""Tests for Crypto Options Black-Scholes Greeks & payoff engine."""
from __future__ import annotations

from app.crypto_futures.crypto_options_engine import price_european_option


def test_call_put_parity_and_greeks_bounds():
    c = price_european_option(spot=50000, strike=50000, time_to_expiry_days=30, implied_vol=0.60, option_type="CALL", risk_free_rate=0.04)
    p = price_european_option(spot=50000, strike=50000, time_to_expiry_days=30, implied_vol=0.60, option_type="PUT", risk_free_rate=0.04)
    assert 0.45 < c["greeks"]["delta"] < 0.65
    assert -0.55 < p["greeks"]["delta"] < -0.35
    assert abs((c["greeks"]["delta"] - p["greeks"]["delta"]) - 1.0) < 1e-4
    assert c["greeks"]["gamma"] > 0 and c["greeks"]["vega_per_1pct_iv"] > 0
    assert c["greeks"]["theta_per_day"] < 0
    assert c["max_profit_long"] == "UNLIMITED"
    assert p["max_profit_long"] == round(50000 - p["used_premium"], 4)
    assert c["execution_allowed"] is False
