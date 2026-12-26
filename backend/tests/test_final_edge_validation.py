"""Regression tests for exact Decimal small-capital sizing (Section 17 fixture)."""

from __future__ import annotations

from app.core.final_edge_validation import (
    calc_exact_min_capital_decimal,
    check_capital_feasibility_decimal,
)


def test_section17_btc_exact_decimal_fixture() -> None:
    """BTC price 48,960.5, min_notional 50, step 0.001 -> min_qty 0.002, min_cap 195.842."""
    r = calc_exact_min_capital_decimal(
        price="48960.5",
        min_notional_usdt="50",
        quantity_step="0.001",
        stop_distance_pct="0.02",
        risk_pct="0.01",
        round_trip_cost_pct="0.0",
    )
    assert r["minimum_valid_quantity"] == 0.002
    assert r["minimum_valid_notional_usdt"] == 97.921
    assert r["min_capital_before_costs_usdt"] == 195.842
    assert r["feasible_100_usdt"] is False
    assert r["feasible_250_usdt"] is True

    # A 100 USDT account MUST return WAIT
    c100 = check_capital_feasibility_decimal(
        "100",
        price="48960.5",
        min_notional_usdt="50",
        quantity_step="0.001",
        stop_distance_pct="0.02",
        risk_pct="0.01",
        round_trip_cost_pct="0.0",
    )
    assert c100["feasible"] is False
    assert c100["decision"] == "WAIT"


def test_cost_inclusive_min_capital_increases_requirement() -> None:
    r_no_cost = calc_exact_min_capital_decimal(
        price="48960.5",
        min_notional_usdt="50",
        quantity_step="0.001",
        stop_distance_pct="0.02",
        risk_pct="0.01",
        round_trip_cost_pct="0.0",
    )
    r_with_cost = calc_exact_min_capital_decimal(
        price="48960.5",
        min_notional_usdt="50",
        quantity_step="0.001",
        stop_distance_pct="0.02",
        risk_pct="0.01",
        round_trip_cost_pct="0.001",  # 10 bps round-trip
    )
    assert r_with_cost["min_capital_after_costs_usdt"] > r_no_cost["min_capital_before_costs_usdt"]


def test_section10_xlmusdt_exact_decimal_fixture() -> None:
    """XLMUSDT price 0.1153, min_notional 5, step 1 -> min_qty 44, min_cap 10.1464 / 10.65372."""
    r = calc_exact_min_capital_decimal(
        price="0.1153",
        min_notional_usdt="5",
        quantity_step="1",
        stop_distance_pct="0.02",
        risk_pct="0.01",
        round_trip_cost_pct="0.001",
    )
    assert r["minimum_valid_quantity"] == 44.0
    assert abs(r["minimum_valid_notional_usdt"] - 5.0732) < 1e-6
    assert abs(r["min_capital_before_costs_usdt"] - 10.1464) < 1e-6
    assert abs(r["min_capital_after_costs_usdt"] - 10.65372) < 1e-6
    assert r["feasible_25_usdt"] is True

