"""Crypto Options Pricing, Greeks & Defined-Risk Payoff Engine (Black-Scholes, pure SciPy/math).

Distinct from ordinary perpetual futures:
- Calculates call/put fair value, Delta, Gamma, Theta (per day), Vega (per 1% IV), Rho
- Intrinsic vs extrinsic value, breakeven, max profit/loss for long call / long put
- Never applies futures strategies blindly to options (`execution_allowed=False`).
"""
from __future__ import annotations

import math
from typing import Any

OPTIONS_ENGINE_VERSION = "crypto-options-bs-v1.0.0"


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def price_european_option(
    *,
    spot: float,
    strike: float,
    time_to_expiry_days: float,
    implied_vol: float,
    option_type: str,
    risk_free_rate: float = 0.04,
    market_premium: float | None = None,
) -> dict[str, Any]:
    """Compute exact Black-Scholes theoretical value, Greeks, intrinsic/extrinsic, and payoff bounds."""
    if spot <= 0 or strike <= 0:
        raise ValueError("spot and strike must be positive")
    if implied_vol <= 0:
        raise ValueError("implied_vol must be positive (e.g. 0.60 for 60%)")
    ot = option_type.upper()
    if ot not in ("CALL", "PUT"):
        raise ValueError("option_type must be CALL or PUT")

    t_years = max(1e-6, float(time_to_expiry_days) / 365.0)
    vol = float(implied_vol)
    r = float(risk_free_rate)
    sqrt_t = math.sqrt(t_years)

    d1 = (math.log(spot / strike) + (r + 0.5 * vol * vol) * t_years) / (vol * sqrt_t)
    d2 = d1 - vol * sqrt_t
    df = math.exp(-r * t_years)

    if ot == "CALL":
        theo = spot * _norm_cdf(d1) - strike * df * _norm_cdf(d2)
        delta = _norm_cdf(d1)
        theta_yr = -(spot * _norm_pdf(d1) * vol) / (2.0 * sqrt_t) - r * strike * df * _norm_cdf(d2)
        rho = strike * t_years * df * _norm_cdf(d2) / 100.0
        intrinsic = max(0.0, spot - strike)
    else:
        theo = strike * df * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
        delta = _norm_cdf(d1) - 1.0
        theta_yr = -(spot * _norm_pdf(d1) * vol) / (2.0 * sqrt_t) + r * strike * df * _norm_cdf(-d2)
        rho = -strike * t_years * df * _norm_cdf(-d2) / 100.0
        intrinsic = max(0.0, strike - spot)

    gamma = _norm_pdf(d1) / (spot * vol * sqrt_t)
    vega_1pct = spot * _norm_pdf(d1) * sqrt_t / 100.0
    prem = float(market_premium) if market_premium is not None and market_premium >= 0 else theo
    extrinsic = max(0.0, prem - intrinsic)
    breakeven = (strike + prem) if ot == "CALL" else max(0.0, strike - prem)

    return {
        "engine_version": OPTIONS_ENGINE_VERSION,
        "option_type": ot,
        "spot": round(spot, 4),
        "strike": round(strike, 4),
        "time_to_expiry_days": round(float(time_to_expiry_days), 2),
        "implied_vol_pct": round(vol * 100.0, 2),
        "theoretical_price": round(theo, 4),
        "used_premium": round(prem, 4),
        "intrinsic_value": round(intrinsic, 4),
        "extrinsic_value": round(extrinsic, 4),
        "breakeven_at_expiry": round(breakeven, 4),
        "max_loss_long": round(prem, 4),
        "max_profit_long": "UNLIMITED" if ot == "CALL" else round(max(0.0, strike - prem), 4),
        "greeks": {
            "delta": round(delta, 5),
            "gamma": round(gamma, 6),
            "theta_per_day": round(theta_yr / 365.0, 4),
            "vega_per_1pct_iv": round(vega_1pct, 4),
            "rho_per_1pct_rate": round(rho, 4),
        },
        "execution_allowed": False,
    }
