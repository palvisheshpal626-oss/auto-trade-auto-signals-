"""Phase 27 Cross-Market Intelligence, Capital Rotation & Systemic Risk Engine.

Version: cf-cross-market-v27.0.0

Non-executing analytical engine:
- Point-in-time market breadth (never treats missing instruments as neutral)
- Rolling BTC/ETH beta, downside beta, and residual return calculator
- Versioned sector classification & inferred rotation quadrant labeling
- Cross-exchange funding interval normalization (to 8h equivalent)
- Stablecoin depeg risk monitor
- Multi-factor systemic risk classifier (`NORMAL` .. `CRITICAL` / `UNCERTAIN`)
- Causal lagged cross-correlation lead-lag check
- Grounded MOTI summary ("Hi Vishesh!")

Safety lock (non-overridable):
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = "DATA_ONLY"
- min_reward_risk = 1.80
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

CROSS_MARKET_VERSION = "cf-cross-market-v27.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
}

SECTOR_MAP_V1: dict[str, list[str]] = {
    "BTCUSDT": ["STORE_OF_VALUE", "LARGE_CAP"],
    "ETHUSDT": ["LAYER_1", "LARGE_CAP"],
    "SOLUSDT": ["LAYER_1", "LARGE_CAP"],
    "BNBUSDT": ["EXCHANGE_TOKEN", "LAYER_1", "LARGE_CAP"],
    "XRPUSDT": ["PAYMENTS", "LARGE_CAP"],
}


def compute_market_breadth(
    returns_pct: list[float | None],
    *,
    eligible_count: int,
    above_ema20_flags: list[bool | None] | None = None,
) -> dict[str, Any]:
    """Compute breadth over observed instruments; excludes missing values explicitly."""
    observed = [float(r) for r in returns_pct if r is not None and math.isfinite(r)]
    n_obs = len(observed)
    n_miss = max(0, eligible_count - n_obs)
    if n_obs == 0:
        return {
            "eligible_count": eligible_count,
            "observed_count": 0,
            "missing_count": n_miss,
            "status": "INSUFFICIENT_DATA",
            "advancing": 0,
            "declining": 0,
            "unchanged": 0,
            "ad_ratio": None,
            "pct_advancing": None,
            "pct_above_ema20": None,
        }
    adv = sum(1 for r in observed if r > 0.0)
    dec = sum(1 for r in observed if r < 0.0)
    unc = n_obs - adv - dec
    ad_ratio = round(adv / dec, 4) if dec > 0 else None

    pct_ema20 = None
    if above_ema20_flags:
        valid_flags = [bool(f) for f in above_ema20_flags if f is not None]
        if valid_flags:
            pct_ema20 = round(sum(valid_flags) / len(valid_flags) * 100.0, 2)

    return {
        "eligible_count": eligible_count,
        "observed_count": n_obs,
        "missing_count": n_miss,
        "status": "OK",
        "advancing": adv,
        "declining": dec,
        "unchanged": unc,
        "ad_ratio": ad_ratio,
        "pct_advancing": round(adv / n_obs * 100.0, 2),
        "pct_above_ema20": pct_ema20,
    }


def compute_dynamic_beta_and_residual(
    asset_returns: np.ndarray,
    bench_returns: np.ndarray,
) -> dict[str, Any]:
    """Compute causal correlation, beta, downside beta, and last residual return."""
    n = min(len(asset_returns), len(bench_returns))
    if n < 15:
        return {"status": "INSUFFICIENT_DATA", "n": n}
    a = np.asarray(asset_returns[-n:], dtype=np.float64)
    b = np.asarray(bench_returns[-n:], dtype=np.float64)
    valid = np.isfinite(a) & np.isfinite(b)
    a, b = a[valid], b[valid]
    if len(a) < 15:
        return {"status": "INSUFFICIENT_DATA", "n": int(len(a))}
    var_b = float(np.var(b, ddof=1))
    std_a = float(np.std(a, ddof=1))
    std_b = float(np.std(b, ddof=1))
    if var_b <= 1e-18 or std_a <= 1e-12 or std_b <= 1e-12:
        return {"status": "DEGENERATE_VARIANCE", "n": int(len(a))}
    cov = float(np.cov(a, b, ddof=1)[0, 1])
    beta = cov / var_b
    corr = cov / (std_a * std_b)

    down_mask = b < 0.0
    down_beta = None
    if int(np.sum(down_mask)) >= 10:
        vb_d = float(np.var(b[down_mask], ddof=1))
        if vb_d > 1e-18:
            down_beta = float(np.cov(a[down_mask], b[down_mask], ddof=1)[0, 1]) / vb_d

    alpha = float(np.mean(a)) - beta * float(np.mean(b))
    residual_last = float(a[-1] - (alpha + beta * b[-1]))
    return {
        "status": "OK",
        "n": int(len(a)),
        "correlation": round(corr, 4),
        "beta": round(beta, 4),
        "downside_beta": round(down_beta, 4) if down_beta is not None else None,
        "last_residual_return": round(residual_last, 6),
    }


def classify_rotation_quadrant(relative_strength: float | None, relative_momentum: float | None) -> dict[str, str]:
    """Label inferred sector rotation quadrant (NOT proven capital flow)."""
    if relative_strength is None or relative_momentum is None:
        return {"quadrant": "UNCERTAIN", "evidence_type": "INFERRED_ROTATION"}
    if relative_strength >= 0 and relative_momentum >= 0:
        q = "LEADING"
    elif relative_strength < 0 and relative_momentum >= 0:
        q = "IMPROVING"
    elif relative_strength >= 0 and relative_momentum < 0:
        q = "WEAKENING"
    else:
        q = "LAGGING"
    return {"quadrant": q, "evidence_type": "INFERRED_ROTATION"}


def normalize_funding_rate_8h(funding_rate: float, *, interval_hours: float) -> float:
    """Normalize exchange funding rates to an 8-hour equivalent."""
    if interval_hours <= 0:
        raise ValueError("interval_hours must be > 0")
    return float(funding_rate) * (8.0 / float(interval_hours))


def check_stablecoin_depeg(
    price_usd: float,
    *,
    symbol: str = "USDT",
    caution_bps: float = 30.0,
    critical_bps: float = 100.0,
) -> dict[str, Any]:
    if price_usd <= 0:
        return {"symbol": symbol, "status": "UNAVAILABLE", "deviation_bps": None}
    dev_bps = abs(price_usd - 1.0) * 10000.0
    if dev_bps >= critical_bps:
        status = "CRITICAL_DEPEG"
    elif dev_bps >= caution_bps:
        status = "CAUTION_DEPEG"
    else:
        status = "NORMAL"
    return {"symbol": symbol, "price_usd": price_usd, "deviation_bps": round(dev_bps, 2), "status": status}


def classify_systemic_risk(
    *,
    btc_vol_ratio: float = 1.0,
    pct_declining: float = 50.0,
    avg_pairwise_corr: float = 0.5,
    stablecoin_status: str = "NORMAL",
    data_available: bool = True,
) -> dict[str, Any]:
    if not data_available:
        return {"level": "UNCERTAIN", "score": None, "reasons": ["DATA_UNAVAILABLE"]}
    score = 0
    reasons: list[str] = []
    if btc_vol_ratio >= 3.0:
        score += 2
        reasons.append(f"BTC_VOL_SHOCK_{btc_vol_ratio:.2f}x")
    elif btc_vol_ratio >= 2.0:
        score += 1
        reasons.append(f"BTC_VOL_ELEVATED_{btc_vol_ratio:.2f}x")
    if pct_declining >= 80.0:
        score += 2
        reasons.append(f"BROAD_SELLOFF_{pct_declining:.1f}%_DECLINING")
    elif pct_declining >= 65.0:
        score += 1
        reasons.append(f"NEGATIVE_BREADTH_{pct_declining:.1f}%")
    if avg_pairwise_corr >= 0.85:
        score += 1
        reasons.append(f"HIGH_CORRELATION_{avg_pairwise_corr:.2f}")
    if stablecoin_status == "CRITICAL_DEPEG":
        score += 3
        reasons.append("STABLECOIN_CRITICAL_DEPEG")
    elif stablecoin_status == "CAUTION_DEPEG":
        score += 1
        reasons.append("STABLECOIN_CAUTION_DEPEG")

    if score >= 5:
        level = "CRITICAL"
    elif score >= 3:
        level = "HIGH"
    elif score >= 1:
        level = "ELEVATED"
    else:
        level = "NORMAL"
    return {"level": level, "score": score, "reasons": reasons}


def compute_lagged_correlation(leader: np.ndarray, follower: np.ndarray, *, max_lag: int = 6) -> list[dict[str, Any]]:
    """Causal lagged correlation: leader[t-lag] vs follower[t]."""
    n = min(len(leader), len(follower))
    out: list[dict[str, Any]] = []
    for lag in range(1, max_lag + 1):
        if n - lag < 20:
            continue
        x = leader[: n - lag]
        y = follower[lag:n]
        valid = np.isfinite(x) & np.isfinite(y)
        x, y = x[valid], y[valid]
        if len(x) < 20 or np.std(x) <= 1e-12 or np.std(y) <= 1e-12:
            out.append({"lag": lag, "corr": None, "n": int(len(x))})
            continue
        c = float(np.corrcoef(x, y)[0, 1])
        out.append({"lag": lag, "corr": round(c, 4), "n": int(len(x))})
    return out


def build_moti_cross_market_summary(
    *,
    breadth_pct_adv: float | None,
    systemic_level: str,
    best_ablation_name: str,
    best_ablation_auc: float | None,
) -> str:
    return (
        f"Hi Vishesh! Latest cross-market breadth shows {breadth_pct_adv}% of observed H1 instruments advancing "
        f"with systemic risk classified as {systemic_level}. "
        f"In the purged ablation experiment, {best_ablation_name} reached AUC {best_ablation_auc}. "
        f"Real-money execution remains disabled and 60/70/80% targets are not yet achieved."
    )
