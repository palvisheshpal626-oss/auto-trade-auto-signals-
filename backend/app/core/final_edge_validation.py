"""Final Economic Edge Validation — Exact Decimal Position Sizing & Accounting Helpers."""

from __future__ import annotations

from decimal import ROUND_CEILING, Decimal
from typing import Any


def calc_exact_min_capital_decimal(
    *,
    price: str | float | Decimal,
    min_notional_usdt: str | float | Decimal,
    quantity_step: str | float | Decimal,
    min_quantity: str | float | Decimal = "0",
    stop_distance_pct: str | float | Decimal = "0.02",
    risk_pct: str | float | Decimal = "0.01",
    round_trip_cost_pct: str | float | Decimal = "0.0",
) -> dict[str, Any]:
    """Section 17 exact Decimal minimum valid quantity and capital calculator.

    Formula:
        minimum_valid_quantity = ceil(max(min_quantity, min_notional / price) / quantity_step) * quantity_step
        minimum_valid_notional = minimum_valid_quantity * price
        total_risk_pct_of_notional = stop_distance_pct + round_trip_cost_pct
        min_capital_required = (minimum_valid_notional * total_risk_pct_of_notional) / risk_pct
    """
    px = Decimal(str(price))
    min_not = Decimal(str(min_notional_usdt))
    step = Decimal(str(quantity_step))
    min_qty = Decimal(str(min_quantity))
    stop_pct = Decimal(str(stop_distance_pct))
    r_pct = Decimal(str(risk_pct))
    cost_pct = Decimal(str(round_trip_cost_pct))

    raw_req_qty = max(min_qty, (min_not / px))
    steps = (raw_req_qty / step).to_integral_value(rounding=ROUND_CEILING)
    min_valid_qty = steps * step
    min_valid_notional = min_valid_qty * px
    gross_stop_risk_usdt = min_valid_notional * stop_pct
    est_cost_usdt = min_valid_notional * cost_pct
    total_risk_usdt = gross_stop_risk_usdt + est_cost_usdt
    min_cap_before_costs = gross_stop_risk_usdt / r_pct
    min_cap_after_costs = total_risk_usdt / r_pct

    return {
        "price": float(px),
        "min_notional_usdt": float(min_not),
        "quantity_step": float(step),
        "minimum_valid_quantity": float(min_valid_qty),
        "minimum_valid_notional_usdt": float(min_valid_notional),
        "gross_stop_risk_usdt": float(gross_stop_risk_usdt),
        "est_cost_usdt": float(est_cost_usdt),
        "total_risk_usdt": float(total_risk_usdt),
        "min_capital_before_costs_usdt": float(min_cap_before_costs),
        "min_capital_after_costs_usdt": float(min_cap_after_costs),
        "feasible_25_usdt": min_cap_after_costs <= Decimal("25"),
        "feasible_50_usdt": min_cap_after_costs <= Decimal("50"),
        "feasible_100_usdt": min_cap_after_costs <= Decimal("100"),
        "feasible_250_usdt": min_cap_after_costs <= Decimal("250"),
        "feasible_500_usdt": min_cap_after_costs <= Decimal("500"),
        "feasible_1000_usdt": min_cap_after_costs <= Decimal("1000"),
    }


def check_capital_feasibility_decimal(
    capital_usdt: str | float | Decimal,
    **kwargs: Any,
) -> dict[str, Any]:
    """Return FEASIBLE or WAIT using exact Decimal min-capital requirement."""
    calc = calc_exact_min_capital_decimal(**kwargs)
    cap = Decimal(str(capital_usdt))
    req = Decimal(str(calc["min_capital_after_costs_usdt"]))
    feasible = cap >= req
    return {
        **calc,
        "account_capital_usdt": float(cap),
        "feasible": feasible,
        "decision": "CAPITAL_FEASIBLE" if feasible else "WAIT",
        "reason": "WITHIN_RISK_AND_STEP_LIMITS" if feasible else "INSUFFICIENT_CAPITAL_FOR_MIN_VALID_QTY",
    }
