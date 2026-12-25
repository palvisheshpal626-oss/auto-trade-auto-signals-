"""Deterministic unit tests for Phase 17 Independent Validator."""

from __future__ import annotations

import math

from app.crypto_futures.fast_backtester import (
    _fast_signal_at,
    precompute_causal_features,
    simulate_slice_fast,
)
from app.crypto_futures.independent_validator import (
    CLS_FROZEN_PROSPECTIVE_CHALLENGER,
    CLS_INSUFFICIENT_EVIDENCE,
    CLS_REJECTED_COST_FRAGILITY,
    CLS_REJECTED_NEGATIVE_EXP,
    SAFETY_LOCK,
    STATUS_PREVIOUSLY_INSPECTED,
    VALIDATOR_VERSION,
    CostModel,
    IndependentEventSimulator,
    SimConfig,
    benjamini_hochberg_fdr,
    block_bootstrap_monte_carlo,
    build_inspection_record,
    classify_challenger,
    compute_deflated_sharpe_penalty,
    compute_trade_metrics,
    losing_streak_stress,
    purged_walk_forward_splits,
    synthetic_shock_stress,
    verify_engine_equivalence,
)
from app.crypto_futures.models import FuturesCandle


def _make_synthetic_candles(n: int = 240, *, start_px: float = 100.0) -> list[FuturesCandle]:
    candles: list[FuturesCandle] = []
    px = start_px
    t0 = 1_700_000_000_000
    for i in range(n):
        drift = 0.25 * math.sin(i / 7.0) + 0.05
        o = px
        c = max(1.0, o + drift)
        h = max(o, c) + 0.6
        l = max(0.5, min(o, c) - 0.6)
        vol = 1000.0 + (i % 15) * 50.0
        candles.append(
            FuturesCandle(
                symbol="BTCUSDT",
                timeframe="H1",
                open_time_ms=t0 + i * 3_600_000,
                close_time_ms=t0 + (i + 1) * 3_600_000 - 1,
                timestamp_utc=f"2025-01-{(i // 24) + 1:02d}T{i % 24:02d}:00:00+00:00",
                open=round(o, 4),
                high=round(h, 4),
                low=round(l, 4),
                close=round(c, 4),
                volume=vol,
                quote_volume=vol * c,
                trades=100,
                taker_buy_base_volume=vol * 0.5,
                taker_buy_quote_volume=vol * 0.5 * c,
                is_closed=True,
                provider="synthetic_test",
            )
        )
        px = c
    return candles


def test_safety_lock_and_inspection_ledger() -> None:
    assert VALIDATOR_VERSION == "cf-independent-validator-v17.0.0"
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["real_account_verdict"] == "NOT_READY_FOR_LIVE"
    assert SAFETY_LOCK["target_status"] == "TARGET_NOT_ACHIEVED"

    candles = _make_synthetic_candles(40)
    r1 = build_inspection_record(candles, inspection_status=STATUS_PREVIOUSLY_INSPECTED, prior_phases=["P16"])
    r2 = build_inspection_record(candles, inspection_status=STATUS_PREVIOUSLY_INSPECTED, prior_phases=["P16"])
    assert r1.sha256 == r2.sha256
    assert r1.row_count == 40
    assert r1.inspection_status == STATUS_PREVIOUSLY_INSPECTED


def test_purged_walk_forward_splits_no_overlap() -> None:
    splits = purged_walk_forward_splits(2000, n_folds=5, min_train_bars=500, purge_bars=48, embargo_bars=24)
    assert len(splits) == 5
    for sp in splits:
        assert sp["train_end"] < sp["test_start"]
        gap = sp["test_start"] - sp["train_end"]
        assert gap >= 48 + 24
        assert sp["test_start"] < sp["test_end"]


def test_engine_equivalence_and_sl_before_tp() -> None:
    candles = _make_synthetic_candles(220)
    feats = precompute_causal_features(candles)
    cm = CostModel(fee_bps_rt=10.0, slippage_bps_rt=4.0, funding_bps_8h=1.0)
    sim = IndependentEventSimulator()

    for sid in ("CF_VOL_EXPANSION", "CF_BREAKOUT_RETEST", "CF_TREND_FOLLOWING"):
        fast_tr = simulate_slice_fast(
            sid, candles, feats, start_idx=65, end_idx=len(candles) - 2, params={},
            fee_bps_rt=cm.fee_bps_rt, slippage_bps_rt=cm.slippage_bps_rt, funding_bps_8h=cm.funding_bps_8h,
            max_hold_bars=48,
        )
        ref_tr = sim.simulate(
            candles,
            lambda i, _s=sid: _fast_signal_at(_s, feats, i, {}),
            start_idx=65, end_idx=len(candles) - 2,
            config=SimConfig(cost_model=cm, max_hold_bars=48, entry_delay_bars=0, gap_through_sl=False),
        )
        eq = verify_engine_equivalence(ref_tr, fast_tr)
        assert eq["exact_match"] is True, f"{sid}: {eq}"

    # Verify conservative SL-before-TP tie-break on ambiguous bar
    c = _make_synthetic_candles(80, start_px=100.0)
    c[66] = c[66].model_copy(update={"open": 100.0, "high": 120.0, "low": 80.0, "close": 100.0})
    one_sig = lambda i: ("LONG", 5.0, 10.0) if i == 65 else (None, 0.0, 0.0)
    out = sim.simulate(c, one_sig, start_idx=65, end_idx=75, config=SimConfig(cost_model=CostModel(0.0, 0.0, 0.0)))
    assert len(out) == 1
    assert out[0]["outcome"] == "SL"


def test_monte_carlo_fdr_dsr_and_challenger_classification() -> None:
    rs = [-1.0, 2.0, -1.0, -1.0, 2.5, -1.0, 1.8, -1.0, -1.0, 2.2, -1.0, -1.0, 2.0, -1.0, 1.9]
    mc = block_bootstrap_monte_carlo(rs, block_size=3, iterations=200, seed=7)
    assert mc["status"] == "COMPLETED"
    assert mc["final_r_p05"] <= mc["final_r_p50"] <= mc["final_r_p95"]

    streak = losing_streak_stress(12)
    assert streak["scenarios"]["risk_1.0pct"]["streak_10_dd_pct"] > 9.0

    shock = synthetic_shock_stress(rs, shock_r=-2.5, shock_prob=0.1, seed=17)
    assert shock["status"] == "COMPLETED"
    assert shock["stressed_expectancy_r"] <= shock["baseline_expectancy_r"]

    fdr = benjamini_hochberg_fdr([0.001, 0.02, 0.5, 0.9], q=0.05)
    assert fdr[0]["significant"] is True
    assert fdr[-1]["significant"] is False

    dsr = compute_deflated_sharpe_penalty(0.25, 100, 70)
    assert dsr["status"] == "COMPLETED"
    assert dsr["adjusted_sharpe_per_trade"] < 0.25

    assert classify_challenger(base_metrics={"trades": 10, "expectancy_r": 0.5}, stress_15x_metrics={"expectancy_r": 0.4}, stress_20x_metrics={"expectancy_r": 0.3})["classification"] == CLS_INSUFFICIENT_EVIDENCE
    assert classify_challenger(base_metrics={"trades": 50, "expectancy_r": -0.05}, stress_15x_metrics={"expectancy_r": -0.1}, stress_20x_metrics={"expectancy_r": -0.15})["classification"] == CLS_REJECTED_NEGATIVE_EXP
    assert classify_challenger(base_metrics={"trades": 50, "expectancy_r": 0.05}, stress_15x_metrics={"expectancy_r": 0.01}, stress_20x_metrics={"expectancy_r": -0.03})["classification"] == CLS_REJECTED_COST_FRAGILITY
    c_ok = classify_challenger(base_metrics={"trades": 50, "expectancy_r": 0.15, "max_dd_r": 12.0}, stress_15x_metrics={"expectancy_r": 0.10}, stress_20x_metrics={"expectancy_r": 0.05})
    assert c_ok["classification"] == CLS_FROZEN_PROSPECTIVE_CHALLENGER
    assert c_ok["live_authorized"] is False

    m = compute_trade_metrics([{"net_r": 2.0, "gross_r": 2.1, "cost_r": 0.1, "hold_hours": 4.0}, {"net_r": -1.0, "gross_r": -0.9, "cost_r": 0.1, "hold_hours": 2.0}])
    assert m["trades"] == 2
    assert m["wins"] == 1
    assert m["losses"] == 1
