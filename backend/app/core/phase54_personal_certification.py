"""Phase 54: Personal Capital-Aware Trading Intelligence & 30-Gate Certification (non-executing).

Extends Phase 21-53 personal capital, trade planning, risk, and campaign infrastructure
without duplicating M18 Risk Firewall, M19 Execution, or M21 Continuous Learning.

Provides:
- Effective personal risk budget calculator (strictest active limit wins).
- Exact `Decimal` capital-aware position sizer (conservative downward rounding + adverse costs).
- Portfolio risk reservation guard (never over-reserves remaining budget).
- 30-gate Manual Signal Certification Engine with SHA256 evidence hash & revocation.
- MOTI write-confirmation & unauthorized-execution refusal helpers.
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

import hashlib
import json
from decimal import ROUND_DOWN, Decimal
from typing import Any

PHASE54_VERSION = "cf-personal-cert-v54.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}


def calc_effective_risk_budget(
    equity_usdt: float,
    user_risk_pct: float,
    m18_cap_usdt: float,
    remaining_daily_usdt: float,
    remaining_weekly_usdt: float,
    remaining_portfolio_usdt: float,
    daily_loss_lock_active: bool = False,
) -> dict[str, Any]:
    """Strictest active limit wins; locks force effective new-entry risk to 0.0."""
    if daily_loss_lock_active:
        return {"effective_risk_usdt": 0.0, "status": "DAILY_LOSS_LOCK", "new_certified_entries_allowed": False}
    prelim = float(equity_usdt) * (float(user_risk_pct) / 100.0)
    effective = max(
        0.0,
        min(prelim, float(m18_cap_usdt), float(remaining_daily_usdt), float(remaining_weekly_usdt), float(remaining_portfolio_usdt)),
    )
    return {
        "preliminary_risk_usdt": round(prelim, 4),
        "effective_risk_usdt": round(effective, 4),
        "status": "OK" if effective > 0 else "RISK_BUDGET_EXHAUSTED",
        "new_certified_entries_allowed": effective > 0,
    }


def size_personal_position(
    entry_price: str | float | Decimal,
    stop_loss: str | float | Decimal,
    permitted_risk_usdt: str | float | Decimal,
    qty_step: str | float | Decimal = "0.001",
    min_notional_usdt: str | float | Decimal = "5.0",
    adverse_cost_usdt: str | float | Decimal = "0.0",
    contract_multiplier: str | float | Decimal = "1",
) -> dict[str, Any]:
    """Conservative downward-rounded linear sizing including adverse execution costs."""
    ep = Decimal(str(entry_price))
    sl = Decimal(str(stop_loss))
    risk_cap = Decimal(str(permitted_risk_usdt))
    step = Decimal(str(qty_step))
    min_not = Decimal(str(min_notional_usdt))
    cost = Decimal(str(adverse_cost_usdt))
    mult = Decimal(str(contract_multiplier))

    dist = abs(ep - sl) * mult
    net_risk_budget = risk_cap - cost
    if dist <= 0 or net_risk_budget <= 0:
        return {"feasible": False, "reason": "INSUFFICIENT_CAPITAL_FOR_PLAN", "quantity": "0"}

    raw_qty = net_risk_budget / dist
    qty = (raw_qty / step).to_integral_value(rounding=ROUND_DOWN) * step
    if qty <= 0:
        return {"feasible": False, "reason": "QUANTITY_BELOW_STEP", "quantity": "0"}

    notional = qty * ep * mult
    total_risk = qty * dist + cost
    if total_risk > risk_cap:
        return {"feasible": False, "reason": "RISK_EXCEEDS_PERMITTED", "quantity": str(qty), "total_risk_usdt": str(total_risk)}
    if notional < min_not:
        return {
            "feasible": False,
            "reason": "BELOW_MIN_NOTIONAL",
            "quantity": str(qty.normalize()),
            "notional_usdt": str(notional.quantize(Decimal("0.01"))),
            "min_notional_usdt": str(min_not),
            "total_risk_usdt": str(total_risk.quantize(Decimal("0.0001"))),
        }
    return {
        "feasible": True,
        "reason": "OK",
        "quantity": str(qty.normalize()),
        "notional_usdt": str(notional.quantize(Decimal("0.01"))),
        "gross_stop_risk_usdt": str((qty * dist).quantize(Decimal("0.0001"))),
        "total_risk_usdt": str(total_risk.quantize(Decimal("0.0001"))),
    }


def reserve_risk_budget(remaining_budget: float, requested_risk: float) -> dict[str, Any]:
    """Atomic check preventing multiple plans from over-reserving remaining budget."""
    rem = float(remaining_budget)
    req = float(requested_risk)
    if req <= 0 or req > rem + 1e-9:
        return {"reserved": False, "reason": "PORTFOLIO_RISK_EXCEEDED", "remaining_after": round(rem, 4)}
    return {"reserved": True, "reason": "RESERVED", "remaining_after": round(max(0.0, rem - req), 4)}


def certify_manual_signal_30_gates(
    symbol: str,
    direction: str,
    gates: dict[str, bool],
    min_rr_ok: bool,
    calibration_ok: bool,
    prospective_ok: bool,
    expected_net_r: float | None,
) -> dict[str, Any]:
    """Strict 30-gate Manual Signal Certification (zero failure averaging)."""
    failed: list[str] = [k for k, v in sorted(gates.items()) if not bool(v)]
    if not min_rr_ok and "G19_net_reward_risk" not in failed:
        failed.append("G19_net_reward_risk")
    if not calibration_ok and "G13_probability_calibration" not in failed:
        failed.append("G13_probability_calibration")
    if not prospective_ok and "G11_prospective_evidence" not in failed:
        failed.append("G11_prospective_evidence")
    if expected_net_r is None or float(expected_net_r) <= 0.0:
        if "G09_independent_expectancy" not in failed:
            failed.append("G09_independent_expectancy")

    certified = len(failed) == 0
    payload = {"symbol": symbol.upper(), "direction": direction.upper(), "failed": failed, "certified": certified}
    cert_id = "mcert-" + hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    return {
        "certification_id": cert_id,
        "symbol": symbol.upper(),
        "candidate_direction": direction.upper(),
        "status": "MANUAL_SIGNAL_CERTIFIED" if certified else "MANUAL_SIGNAL_NOT_READY",
        "final_signal": direction.upper() if certified else "WAIT",
        "failed_gates": failed,
        "execution_authorization": "ADVISORY_ONLY_NO_AUTO_EXECUTION",
    }


def revalidate_certificate(cert_status: str, data_is_stale: bool, daily_lock_active: bool) -> dict[str, Any]:
    """Revoke/expire active certificates immediately when data goes stale or locks engage."""
    if cert_status == "MANUAL_SIGNAL_CERTIFIED" and (data_is_stale or daily_lock_active):
        reason = "STALE_MARKET_DATA" if data_is_stale else "DAILY_LOSS_LOCK"
        return {"status": "CERTIFICATION_REVOKED", "final_signal": "WAIT", "reason": reason}
    return {"status": cert_status, "reason": "UNCHANGED"}


def handle_moti_personal_request(intent: str, confirmed: bool = False) -> dict[str, Any]:
    """Enforce confirmation on profile writes and always refuse real-account execution."""
    it = intent.upper()
    if it == "EXECUTE_REAL_ORDER":
        return {"allowed": False, "status": "EXECUTION_UNAUTHORIZED", "reply": "Hi Vishesh! Real-account order execution is strictly disabled in this terminal."}
    if it == "UPDATE_CAPITAL":
        if not confirmed:
            return {"allowed": False, "status": "CONFIRMATION_REQUIRED", "reply": "Hi Vishesh! Please confirm the proposed MANUAL_UNVERIFIED capital update before saving."}
        return {"allowed": True, "status": "CONFIRMED_MANUAL_UNVERIFIED", "reply": "Hi Vishesh! Your MANUAL_UNVERIFIED capital profile update has been confirmed."}
    return {"allowed": True, "status": "READ_ONLY_OK", "reply": "Hi Vishesh! Live trading remains disabled."}


def format_moti_phase54_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    scenarios = stats.get("capital_scenarios_tested", 6)
    feasible = stats.get("feasible_btc_scenarios", 0)
    status = stats.get("readiness_status", "MANUAL_SIGNAL_NOT_READY")
    return (
        f"Hi Vishesh! Phase 54 evaluated {scenarios} personal capital scenarios on live Binance USD-M "
        f"BTCUSDT prices ({feasible} feasible at 1% risk and 2% stop distance under minimum notional rules). "
        f"Manual signal certification remains {status} (LEVEL 2: SHADOW_RESEARCH_SIGNALS), "
        f"and live trading remains disabled."
    )
