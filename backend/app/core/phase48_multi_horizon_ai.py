"""Phase 48: Multi-Horizon AI Prediction, Quantile Forecasting & Ensemble Engine (non-executing).

Extends Phase 32 & Phase 47 research infrastructure without duplicating M18 Risk Firewall,
M19 Execution, or M21 Continuous Learning.

Provides:
- Point forecast & quantile price range converter (`forecast_price_range`) with strict
  quantile-ordering validation (`Q10 <= Q50 <= Q90`).
- Exact expected net outcome calculators (`calc_expected_net_r`, `calc_candidate_expected_r`).
- Delayed outcome availability guard (`is_outcome_available_for_learning`).
- Calibration availability sanitizer (`sanitize_calibrated_probability` -> `None` when invalid).
- Model disagreement resolver (returns `WAIT` on unresolved disagreement).
- Grounded MOTI prediction summary formatter (`Hi Vishesh!`).

Hard safety lock:
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = DATA_ONLY
- min_reward_risk = 1.80
- execution_allowed = False
"""

from __future__ import annotations

import math
from typing import Any

PHASE48_VERSION = "cf-multi-horizon-ai-v48.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}


def forecast_point_price(reference_price: float, predicted_simple_return: float) -> float:
    if reference_price <= 0 or not (math.isfinite(reference_price) and math.isfinite(predicted_simple_return)):
        raise ValueError("Invalid inputs for point price forecast")
    return round(float(reference_price) * (1.0 + float(predicted_simple_return)), 6)


def forecast_price_range(
    reference_price: float,
    q10_ret: float,
    q50_ret: float,
    q90_ret: float,
    allow_isotonic_sort_repair: bool = False,
) -> dict[str, Any]:
    """Convert simple return quantiles into price quantiles, catching invalid crossing."""
    if reference_price <= 0 or not all(math.isfinite(x) for x in (reference_price, q10_ret, q50_ret, q90_ret)):
        return {"valid": False, "reason": "NON_FINITE_INPUT"}

    crossed = not (q10_ret <= q50_ret <= q90_ret)
    if crossed and not allow_isotonic_sort_repair:
        return {
            "valid": False,
            "reason": "INVALID_QUANTILE_ORDERING",
            "raw_quantiles": [q10_ret, q50_ret, q90_ret],
        }

    vals = sorted([float(q10_ret), float(q50_ret), float(q90_ret)]) if crossed else [float(q10_ret), float(q50_ret), float(q90_ret)]
    return {
        "valid": True,
        "repaired_crossing": crossed,
        "reference_price": float(reference_price),
        "q10_price": round(reference_price * (1.0 + vals[0]), 6),
        "q50_price": round(reference_price * (1.0 + vals[1]), 6),
        "q90_price": round(reference_price * (1.0 + vals[2]), 6),
    }


def calc_expected_net_r(p_win: float, avg_win_r: float, p_loss: float, avg_loss_r: float) -> float:
    """Expected net R = p_win * avg_win_r - p_loss * |avg_loss_r|."""
    return round(float(p_win) * float(avg_win_r) - float(p_loss) * abs(float(avg_loss_r)), 6)


def calc_candidate_expected_r(
    entry_fill_prob: float,
    conditional_expected_r: float,
    unfilled_cost_r: float = 0.0,
) -> float:
    """Expected R per candidate accounting for entry fill probability."""
    p_fill = float(entry_fill_prob)
    return round(p_fill * float(conditional_expected_r) + (1.0 - p_fill) * (-abs(float(unfilled_cost_r))), 6)


def is_outcome_available_for_learning(outcome_finalized_ts_ms: int, current_ts_ms: int) -> bool:
    """Delayed-feedback guard: outcome unavailable before verified finalization timestamp."""
    return int(outcome_finalized_ts_ms) <= int(current_ts_ms)


def sanitize_calibrated_probability(raw_score: float | None, calibration_valid: bool) -> float | None:
    """Never substitute raw model score when calibration is unavailable/invalid."""
    if not calibration_valid or raw_score is None or not math.isfinite(float(raw_score)):
        return None
    val = float(raw_score)
    if val < 0.0 or val > 1.0:
        return None
    return round(val, 6)


def resolve_model_disagreement(votes: list[str]) -> str:
    """Return majority direction only when consensus >= 67%, else WAIT."""
    if not votes:
        return "WAIT"
    cleaned = [v.upper() for v in votes if v.upper() in {"LONG", "SHORT", "WAIT"}]
    if not cleaned:
        return "WAIT"
    long_c = cleaned.count("LONG")
    short_c = cleaned.count("SHORT")
    n = len(cleaned)
    if long_c / n >= 0.67:
        return "LONG"
    if short_c / n >= 0.67:
        return "SHORT"
    return "WAIT"


def format_moti_phase48_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI prediction summary starting with 'Hi Vishesh!'."""
    n_models = stats.get("models_evaluated", 0)
    horizons = stats.get("horizons", "4h/24h/72h")
    best_auc = stats.get("best_auc", "n/a")
    cov = stats.get("q10_q90_coverage_pct", "n/a")
    return (
        f"Hi Vishesh! Phase 48 trained and compared {n_models} model families across {horizons} horizons "
        f"for LONG and SHORT Crypto Futures forecasting. Best OOS classifier AUC was {best_auc}, "
        f"and empirical Q10-Q90 interval coverage was {cov}%. Calibrated probabilities remain unavailable "
        f"and live trading remains disabled."
    )
