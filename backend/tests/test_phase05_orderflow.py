"""Phase 05 — Deterministic tests for order flow, exact Binance semantics, order book, VP & derivatives."""
from __future__ import annotations

import math

from app.crypto_futures.orderflow_intelligence import (
    classify_price_oi_matrix,
    compute_mark_index_basis_bps,
    compute_orderbook_metrics,
    compute_trade_flow_metrics,
    compute_volume_profile,
    map_liquidation_side,
    normalize_binance_agg_trade,
    summarize_orderflow_state,
)


def test_binance_agg_trade_aggressor_side_semantics():
    # Official Binance: m=True (buyer is maker) -> SELL aggressor
    t_sell = normalize_binance_agg_trade({"a": 1, "p": "50000.0", "q": "0.5", "T": 1000, "m": True}, "BTCUSDT")
    t_buy = normalize_binance_agg_trade({"a": 2, "p": "50001.0", "q": "1.0", "T": 1001, "m": False}, "BTCUSDT")
    assert t_sell["aggressor_side"] == "SELL"
    assert t_buy["aggressor_side"] == "BUY"
    assert map_liquidation_side("SELL") == "LONG_LIQUIDATED"
    assert map_liquidation_side("BUY") == "SHORT_LIQUIDATED"


def test_orderbook_crossed_and_valid_metrics():
    crossed = compute_orderbook_metrics([["101", "1"]], [["100", "1"]])
    assert crossed["valid"] is False
    assert crossed["status"] == "INVALID_CROSSED_BOOK"

    valid = compute_orderbook_metrics(
        [["100.0", "3.0"], ["99.9", "2.0"]],
        [["100.1", "1.0"], ["100.2", "1.0"]],
    )
    assert valid["valid"] is True
    assert math.isclose(valid["touch_imbalance"], 0.5, rel_tol=1e-4)
    assert valid["microprice"] > valid["mid_price"]  # bid qty > ask qty pulls microprice up


def test_trade_flow_delta_cvd_and_absorption():
    trades = [
        normalize_binance_agg_trade({"a": 1, "p": "100.0", "q": "10.0", "T": 1, "m": True}, "SOLUSDT"),
        normalize_binance_agg_trade({"a": 2, "p": "100.0", "q": "10.0", "T": 2, "m": True}, "SOLUSDT"),
        normalize_binance_agg_trade({"a": 3, "p": "100.05", "q": "2.0", "T": 3, "m": False}, "SOLUSDT"),
    ]
    tf = compute_trade_flow_metrics(trades)
    assert tf["status"] == "OK"
    assert tf["delta_qty"] == -18.0
    assert tf["absorption_hypothesis"] == "POTENTIAL_BUY_ABSORPTION"


def test_volume_profile_poc_vah_val_and_derivatives():
    vp = compute_volume_profile([100, 101, 102, 103, 104], [10, 50, 200, 40, 10], num_bins=5)
    assert vp["status"] == "OK"
    assert vp["val"] <= vp["poc"] <= vp["vah"]
    assert classify_price_oi_matrix(1.0, -2.0) == "PRICE_UP_OI_DOWN_POSSIBLE_SHORT_COVERING"
    assert math.isclose(compute_mark_index_basis_bps(100.1, 100.0), 10.0, rel_tol=1e-3)

    s = summarize_orderflow_state(
        symbol="BTCUSDT",
        trades=[],
        bids=[["100", "2"]],
        asks=[["100.1", "1"]],
        mark_price=100.05,
        index_price=100.0,
        funding_rate=0.0001,
        open_interest=50000.0,
    )
    assert s["is_win_probability"] is False
    assert s["execution_allowed"] is False
