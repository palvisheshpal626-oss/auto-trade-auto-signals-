"""Unit tests for dynamic economic cost engine (zero double-counting, signed funding, net R:R gate)."""
from __future__ import annotations

from decimal import Decimal

from app.crypto_futures.dynamic_cost_engine import TradeCostInput, evaluate_dynamic_trade_costs


def test_short_funding_credit_vs_long_funding_cost():
    base = dict(
        entry_price=Decimal("100"),
        entry_fee_bps=Decimal("5"),
        tp_exit_fee_bps=Decimal("2"),
        sl_exit_fee_bps=Decimal("5"),
        spread_bps=Decimal("2"),
        entry_slippage_bps=Decimal("2"),
        sl_slippage_bps=Decimal("4"),
        funding_bps_per_8h=Decimal("2"),
        expected_hold_hours=Decimal("24"),
    )
    res_l = evaluate_dynamic_trade_costs(
        TradeCostInput(direction="LONG", stop_loss=Decimal("97"), take_profit=Decimal("106"), **base)
    )
    res_s = evaluate_dynamic_trade_costs(
        TradeCostInput(direction="SHORT", stop_loss=Decimal("103"), take_profit=Decimal("94"), **base)
    )
    assert res_l["signed_funding_bps"] == 6.0
    assert res_s["signed_funding_bps"] == -6.0
    assert res_s["net_rr"] > res_l["net_rr"]
    assert res_l["expected_net_value_r"] is None
    assert res_l["expected_value_status"] == "CALIBRATED_PROBABILITY_UNAVAILABLE"


def test_limit_entry_avoids_entry_spread_and_slippage():
    mkt = evaluate_dynamic_trade_costs(
        TradeCostInput(direction="SHORT", entry_price=Decimal("100"), stop_loss=Decimal("103"), take_profit=Decimal("94"), entry_is_limit=False)
    )
    lmt = evaluate_dynamic_trade_costs(
        TradeCostInput(direction="SHORT", entry_price=Decimal("100"), stop_loss=Decimal("103"), take_profit=Decimal("94"), entry_is_limit=True)
    )
    assert lmt["net_rr"] > mkt["net_rr"]
    assert lmt["passes_min_net_rr_1_80"] is True
    assert lmt["gross_rr"] == 2.0


def test_expected_net_value_with_validated_prob():
    res = evaluate_dynamic_trade_costs(
        TradeCostInput(
            direction="SHORT", entry_price=Decimal("100"), stop_loss=Decimal("103"), take_profit=Decimal("94"),
            entry_is_limit=True, validated_win_prob=Decimal("0.45"),
        )
    )
    assert res["expected_value_status"] == "AVAILABLE"
    assert res["expected_net_value_r"] is not None and res["expected_net_value_r"] > 0
