"""Phase 50: High-Precision Entry, Exit, Stop-Loss & Take-Profit Engine (non-executing).

Extends Phase 21-49 trade planning, risk, and settlement engines without duplicating
M18 Risk Firewall, M19 Execution, or M21 Continuous Learning.

Provides:
- Exact `Decimal` net reward-risk geometry evaluator (`evaluate_net_rr_geometry`).
- Unauthorized stop-widening prevention (`validate_stop_modification`).
- Monotonic trailing stop updater (`update_trailing_stop`).
- Anti-chase entry zone validator (`check_entry_overextension`).
- Exact partial take-profit quantity allocator (`allocate_tp_quantities`).
- Fill-rate-aware candidate expectancy comparator (`compare_fill_policy`).
- Grounded MOTI summary formatter (`Hi Vishesh!`).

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

from decimal import ROUND_DOWN, Decimal
from typing import Any

PHASE50_VERSION = "cf-entry-exit-v50.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}


def evaluate_net_rr_geometry(
    direction: str,
    entry_price: str | float | Decimal,
    stop_loss: str | float | Decimal,
    target_price: str | float | Decimal,
    quantity: str | float | Decimal,
    total_round_trip_cost: str | float | Decimal = "0",
    min_rr: str | float | Decimal = "1.80",
) -> dict[str, Any]:
    """Exact Decimal net reward-risk evaluator accounting for round-trip costs."""
    d = direction.upper()
    if d not in {"LONG", "SHORT"}:
        raise ValueError(f"Direction must be LONG or SHORT, got {direction}")
    ep = Decimal(str(entry_price))
    sl = Decimal(str(stop_loss))
    tp = Decimal(str(target_price))
    qty = Decimal(str(quantity))
    cost = Decimal(str(total_round_trip_cost))
    min_r = Decimal(str(min_rr))

    if d == "LONG":
        if not (sl < ep < tp):
            return {"accepted": False, "reason": "STOP_GEOMETRY_INVALID"}
        gross_reward = (tp - ep) * qty
        gross_loss = (ep - sl) * qty
    else:
        if not (tp < ep < sl):
            return {"accepted": False, "reason": "STOP_GEOMETRY_INVALID"}
        gross_reward = (ep - tp) * qty
        gross_loss = (sl - ep) * qty

    net_reward = gross_reward - cost
    econ_loss = gross_loss + cost
    if econ_loss <= 0 or net_reward <= 0:
        return {
            "accepted": False,
            "reason": "INSUFFICIENT_REWARD_RISK",
            "planned_net_reward": str(net_reward),
            "planned_economic_loss": str(econ_loss),
            "net_rr": 0.0,
        }
    net_rr = net_reward / econ_loss
    accepted = net_rr >= min_r
    return {
        "accepted": accepted,
        "reason": "OK" if accepted else "INSUFFICIENT_REWARD_RISK",
        "planned_net_reward": str(net_reward.quantize(Decimal("0.0001"))),
        "planned_economic_loss": str(econ_loss.quantize(Decimal("0.0001"))),
        "net_rr": round(float(net_rr), 6),
    }


def validate_stop_modification(
    direction: str,
    original_stop: float,
    proposed_stop: float,
    authorized_risk_increase: bool = False,
) -> dict[str, Any]:
    """Block unauthorized stop widening (LONG cannot lower stop; SHORT cannot raise stop)."""
    d = direction.upper()
    if authorized_risk_increase:
        return {"allowed": True, "reason": "EXPLICIT_AUTHORIZATION"}
    if d == "LONG" and float(proposed_stop) < float(original_stop):
        return {"allowed": False, "reason": "UNAUTHORIZED_STOP_WIDENING_LONG"}
    if d == "SHORT" and float(proposed_stop) > float(original_stop):
        return {"allowed": False, "reason": "UNAUTHORIZED_STOP_WIDENING_SHORT"}
    return {"allowed": True, "reason": "PROTECTIVE_OR_UNCHANGED"}


def update_trailing_stop(direction: str, current_stop: float, candidate_stop: float) -> float:
    """Monotonic protective trailing stop."""
    d = direction.upper()
    if d == "LONG":
        return max(float(current_stop), float(candidate_stop))
    if d == "SHORT":
        return min(float(current_stop), float(candidate_stop))
    raise ValueError(f"Direction must be LONG or SHORT, got {direction}")


def check_entry_overextension(
    direction: str,
    zone_low: float,
    zone_high: float,
    current_price: float,
    atr: float | None = None,
    max_atr_chase: float = 1.0,
) -> dict[str, Any]:
    """Prevent chasing price beyond the original validated entry zone."""
    d = direction.upper()
    px = float(current_price)
    zl, zh = float(zone_low), float(zone_high)
    if zl <= px <= zh:
        return {"status": "ENTRY_READY", "chase_distance": 0.0}
    if d == "LONG" and px > zh:
        dist = px - zh
        if atr is None or atr <= 0 or (dist / atr) > max_atr_chase:
            return {"status": "ENTRY_OVEREXTENDED", "action": "WAIT_FOR_PULLBACK", "chase_distance": round(dist, 6)}
        return {"status": "WAIT_FOR_RETEST", "chase_distance": round(dist, 6)}
    if d == "SHORT" and px < zl:
        dist = zl - px
        if atr is None or atr <= 0 or (dist / atr) > max_atr_chase:
            return {"status": "ENTRY_OVEREXTENDED", "action": "WAIT_FOR_PULLBACK", "chase_distance": round(dist, 6)}
        return {"status": "WAIT_FOR_RETEST", "chase_distance": round(dist, 6)}
    return {"status": "WAIT_FOR_CONFIRMATION", "chase_distance": 0.0}


def allocate_tp_quantities(
    total_qty: str | float | Decimal,
    weights: list[float],
    qty_step: str | float | Decimal = "0.001",
) -> list[str]:
    """Allocate exact rounded partial TP quantities summing to total_qty."""
    tq = Decimal(str(total_qty))
    step = Decimal(str(qty_step))
    if abs(sum(weights) - 1.0) > 1e-6:
        raise ValueError("TP allocation weights must sum to 1.0")
    allocs: list[Decimal] = []
    remaining = tq
    for w in weights[:-1]:
        raw = tq * Decimal(str(w))
        q = (raw / step).to_integral_value(rounding=ROUND_DOWN) * step
        allocs.append(q)
        remaining -= q
    allocs.append(remaining)
    return [str(a.normalize()) for a in allocs]


def compare_fill_policy(filled_n: int, total_candidates: int, conditional_expectancy_r: float) -> dict[str, Any]:
    """Compare conditional expectancy against per-candidate expectancy (avoids selective bias)."""
    fill_rate = float(filled_n) / max(1, int(total_candidates))
    return {
        "filled_n": int(filled_n),
        "total_candidates": int(total_candidates),
        "fill_rate": round(fill_rate, 4),
        "conditional_expectancy_r": round(float(conditional_expectancy_r), 6),
        "per_candidate_expectancy_r": round(fill_rate * float(conditional_expectancy_r), 6),
    }


def format_moti_phase50_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI trade-timing summary starting with 'Hi Vishesh!'."""
    mae_cov = stats.get("mae_q90_coverage_pct", "n/a")
    mfe_cov = stats.get("mfe_q90_coverage_pct", "n/a")
    pullback_fr = stats.get("pullback_fill_rate_pct", "n/a")
    return (
        f"Hi Vishesh! Phase 50 completed entry/exit timing research and causal MAE/MFE quantile "
        f"modeling (Q90 coverage: MAE {mae_cov}%, MFE {mfe_cov}%; pullback entry fill rate {pullback_fr}%). "
        f"Minimum net reward-risk remains 1.80, manual signal readiness remains MANUAL_SIGNAL_NOT_READY, "
        f"and live trading remains disabled."
    )
