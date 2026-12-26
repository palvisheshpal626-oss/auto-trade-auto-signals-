"""Phase 57: Institutional Market Microstructure, Liquidity & Derivatives tests."""

from __future__ import annotations

from pathlib import Path

from app.core.phase57_microstructure_engine import (
    PROVIDER_CAPABILITIES,
    SAFETY_LOCK,
    WAIT_REASONS,
    MarketMicrostructureIntelligenceEngine,
    calc_microprice,
    calc_net_reward_risk,
    calc_order_book_imbalance,
    calc_spread_metrics,
    calc_volume_delta,
    check_personal_capital_liquidity,
    classify_historical_heatmap_availability,
    classify_liquidity_regime,
    classify_wall_disappearance,
    compute_depth_bands,
    evaluate_32_acceptance_gates,
    evaluate_cross_exchange_divergence,
    format_moti_phase57_summary,
    simulate_limit_entry_fill,
    throttle_research_worker,
    validate_order_book,
    walk_order_book_for_qty,
)


def test_phase57_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section109_fixtures_a_b_c_formulas() -> None:
    # Fixture A: (600 - 400) / 1000 = 0.20
    assert calc_order_book_imbalance(600, 400) == 0.20
    assert calc_order_book_imbalance(0, 0) is None

    # Fixture B: (102*3 + 100*1) / 4 = 101.5
    assert calc_microprice(100.0, 102.0, 3.0, 1.0) == 101.5
    assert calc_microprice(100.0, 102.0, 0.0, 0.0) is None

    # Fixture C: 150 - 90 = +60
    assert calc_volume_delta(150.0, 90.0) == 60.0

    sp = calc_spread_metrics(100.0, 100.1)
    assert sp["valid"] is True
    assert sp["spread_bps"] > 9.9


def test_section109_fixtures_d_e_f_orderbook_and_execution() -> None:
    # Fixture D: sequence gap -> BOOK_RESYNC_REQUIRED, signals blocked
    d = validate_order_book(
        [(100.0, 1.0)], [(101.0, 1.0)], last_update_id=105, expected_update_id=101
    )
    assert d["status"] == "BOOK_RESYNC_REQUIRED"
    assert d["signals_allowed"] is False

    # Crossed book rejected
    crossed = validate_order_book([(102.0, 1.0)], [(101.0, 1.0)])
    assert crossed["status"] == "BOOK_RESYNC_REQUIRED"
    assert crossed["signals_allowed"] is False

    # Stale book rejected
    stale = validate_order_book([(100.0, 1.0)], [(101.0, 1.0)], age_ms=9000.0, max_age_ms=5000.0)
    assert stale["status"] == "BOOK_STALE"
    assert stale["signals_allowed"] is False

    # Fixture E: wall disappears without supporting execution -> withdrawal, not sweep
    e = classify_wall_disappearance(wall_notional_before=1_000_000.0, executed_notional_same_window=50_000.0)
    assert e["confirmed_sweep"] is False
    assert e["classification"] == "LIQUIDITY_WITHDRAWAL_OBSERVATION"

    # Fixture F: candle touch alone -> no guaranteed fill
    f = simulate_limit_entry_fill(candle_touched_limit=True, verified_trade_through_or_queue_fill=False)
    assert f["filled"] is False
    assert f["status"] == "NO_GUARANTEED_FILL"


def test_section109_fixtures_g_h_i_j_k_l() -> None:
    # Fixture G: (40 - 3) / (20 + 3) = 37 / 23 = 1.6087 < 1.80 -> REJECT
    g = calc_net_reward_risk(40.0, 20.0, 3.0, min_rr=1.80)
    assert g["net_reward_risk"] == 1.6087
    assert g["qualified"] is False
    assert g["reason"] == "INSUFFICIENT_NET_REWARD_RISK"

    # Fixture H: 100 USDT account cannot meet 100 USDT min notional at 1% risk / 2% stop
    h = check_personal_capital_liquidity(100.0, 50_000.0, stop_distance_pct=0.02, risk_pct=0.01, min_notional_usdt=100.0)
    assert h["feasible"] is False
    assert h["decision"] == "WAIT"
    assert h["reason"] == "INSUFFICIENT_CAPITAL"

    # Fixture I: research candidate not promoted when gates fail
    i = evaluate_32_acceptance_gates({"G01_dependency_integration": True, "G18_positive_net_expectancy": False})
    assert i["status"] == "MANUAL_SIGNAL_NOT_READY"
    assert i["economic_edge_status"] == "NO_VALIDATED_ECONOMIC_EDGE"
    assert i["real_execution_authorized"] is False

    # Fixture J: provider liquidation coverage limitation disclosed
    assert "NOT exhaustive" in PROVIDER_CAPABILITIES["binance_usdm"]["liquidation_coverage_note"]

    # Fixture K: no fabricated historical order-book heatmap
    k = classify_historical_heatmap_availability(has_l2_snapshots=False)
    assert k["available"] is False
    assert k["fabricated"] is False

    # Fixture L: research throttled on excessive RAM, critical services survive
    l = throttle_research_worker(92.0, max_ram_pct=85.0)
    assert l["action"] == "THROTTLE_OR_PAUSE_RESEARCH"
    assert l["critical_services_operational"] is True


def test_depth_bands_walk_book_and_cross_exchange() -> None:
    bids = [(100.0, 2.0), (99.9, 5.0), (99.5, 10.0)]
    asks = [(100.1, 1.0), (100.2, 4.0), (100.5, 10.0)]
    db = compute_depth_bands(bids, asks)
    assert db["valid"] is True
    assert "25bps" in db["bands"]
    assert db["bands"]["10bps"]["total_notional"] > 0

    w = walk_order_book_for_qty(asks, target_qty=3.0, side="BUY")
    assert w["filled_qty"] == 3.0
    assert w["unfilled_qty"] == 0.0
    assert w["levels_consumed"] == 2
    assert w["slippage_bps"] > 0

    assert classify_liquidity_regime(0.8, 5_000_000.0) == "DEEP_LIQUIDITY"
    assert classify_liquidity_regime(20.0, 10_000.0) == "LIQUIDITY_VACUUM"
    assert classify_liquidity_regime(1.0, 5_000_000.0, book_status="BOOK_STALE") == "UNCERTAIN"

    ce = evaluate_cross_exchange_divergence({"binance": 100_000.0, "bybit": 100_010.0, "okx": 100_005.0})
    assert ce["status"] == "SYNCHRONIZED_DIRECTION"

    eng = MarketMicrostructureIntelligenceEngine()
    hs = eng.health_status()
    assert hs["venues_registered"] == 7
    assert len(hs["sub_engines"]) == 9
    assert "ORDER_BOOK_STALE" in WAIT_REASONS

    msg = format_moti_phase57_summary({"synced_books": 5, "venues_verified": 3, "trades_processed": 500})
    assert msg.startswith("Hi Vishesh!")
    assert "live trading remains disabled" in msg.lower()


def test_phase57_artifacts_exist() -> None:
    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    artifacts = list(docs_dir.glob("PHASE_57_*"))
    assert len(artifacts) >= 60, f"Expected >= 60 Phase 57 artifacts, found {len(artifacts)}"
    for fp in artifacts:
        assert fp.stat().st_size > 80, f"Artifact too small: {fp.name}"
