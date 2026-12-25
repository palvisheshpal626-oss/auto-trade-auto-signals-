"""Deterministic unit tests for Phase 31 Smart Execution & Liquidity Engine."""

from __future__ import annotations

from app.core.smart_execution_engine import (
    SAFETY_LOCK,
    SMART_EXEC_VERSION,
    analyze_order_book,
    build_moti_liquidity_summary,
    check_entry_deviation,
    compute_implementation_shortfall_bps,
    estimate_depth_walk_slippage,
    liquidity_capped_quantity,
)


def test_safety_lock_and_order_book_analysis() -> None:
    assert SMART_EXEC_VERSION == "cf-smart-execution-v31.0.0"
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["min_reward_risk"] == 1.80

    # Empty / crossed books fail closed
    assert analyze_order_book([], [])["status"] == "DATA_UNAVAILABLE"
    assert analyze_order_book([(102.0, 1.0)], [(101.0, 1.0)])["status"] == "CROSSED_BOOK"

    bids = [(100.0, 10.0), (99.9, 20.0), (99.5, 50.0)]
    asks = [(100.1, 10.0), (100.2, 20.0), (100.6, 50.0)]
    ob = analyze_order_book(bids, asks, top_n=20)
    assert ob["status"] == "SYNCHRONIZED"
    assert ob["best_bid"] == 100.0 and ob["best_ask"] == 100.1
    assert ob["spread_bps"] > 0
    assert ob["execution_allowed"] is False
    assert "10bps" in ob["depth_bands"]
    assert -1.0 <= ob["imbalance_top20"] <= 1.0


def test_depth_walk_deviation_cap_shortfall_and_moti() -> None:
    bids = [(100.0, 10.0), (99.9, 50.0)]
    asks = [(100.1, 10.0), (100.2, 50.0)]

    w_buy = estimate_depth_walk_slippage(side="BUY", target_notional_usd=1500.0, bids=bids, asks=asks)
    assert w_buy["sufficient_depth"] is True
    assert w_buy["levels_consumed"] == 2
    assert w_buy["avg_fill_price"] > 100.1
    assert w_buy["slippage_bps_vs_mid"] > 0

    w_huge = estimate_depth_walk_slippage(side="BUY", target_notional_usd=999999.0, bids=bids, asks=asks)
    assert w_huge["sufficient_depth"] is False
    assert w_huge["unfilled_notional_usd"] > 0

    assert check_entry_deviation(planned_entry=100.0, executable_price=100.1, max_deviation_bps=20.0)["valid"] is True
    assert check_entry_deviation(planned_entry=100.0, executable_price=101.0, max_deviation_bps=20.0)["status"] == "ENTRY_INVALIDATED"

    cap = liquidity_capped_quantity(risk_based_qty=10.0, margin_based_qty=8.0, visible_depth_10bps_qty=20.0, max_depth_participation=0.10)
    assert cap["final_qty"] == 2.0 and cap["binding_constraint"] == "LIQUIDITY"

    isf = compute_implementation_shortfall_bps(direction="BUY", decision_price=100.0, avg_fill_price=100.1, fee_bps=5.0)
    assert abs(isf - 15.0) < 1e-4

    moti = build_moti_liquidity_summary(symbol="BTCUSDT", regime="HIGH_LIQUIDITY", spread_bps=0.02, slippage_10k_bps=0.0099)
    assert moti.startswith("Hi Vishesh!")
    assert "BTCUSDT" in moti and "HIGH_LIQUIDITY" in moti and "disabled" in moti
