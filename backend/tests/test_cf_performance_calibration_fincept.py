"""TEST_FIXTURE unit tests for Crypto Futures performance math, probability calibration & clean-room Fincept adapters.

All records constructed here are isolated synthetic TEST_FIXTURE objects in tmp_path SQLite —
never mixed with live performance databases.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.crypto_futures.fincept_quant_adapter import (
    ReflexionLossStore,
    compute_tail_risk_cvar,
    compute_triple_barrier_labels,
)
from app.crypto_futures.models import (
    FuturesCandle,
    FuturesSignalDirection,
    FuturesSignalLifecycle,
    FuturesSignalRecord,
)
from app.crypto_futures.probability_engine import (
    PF_NO_LOSSES_LABEL,
    WIN_PROB_UNAVAILABLE,
    build_ten_signal_view,
    calibrate_probability_model,
    classify_strategy_status,
    compute_bucket_metrics,
    predict_calibrated_prob,
    wilson_ci_95,
)
from app.crypto_futures.signal_store import FuturesSignalStore
from app.persistence.sqlite_store import SQLiteStore


def _mk_sig(
    idx: int,
    *,
    outcome: str = "UNRESOLVED",
    direction: FuturesSignalDirection = FuturesSignalDirection.LONG,
    net_r: float | None = None,
    gross_r: float | None = None,
    strategy_id: str = "CF_MOMENTUM",
    rank_score: float = 65.0,
    source_mode: str = "SHADOW",
    state: FuturesSignalLifecycle = FuturesSignalLifecycle.TP2_HIT,
    hold_m: float = 30.0,
) -> FuturesSignalRecord:
    base = datetime(2026, 12, 1, tzinfo=UTC) + timedelta(hours=idx)
    return FuturesSignalRecord(
        signal_id=f"TEST_FIXTURE-{idx}",
        dedup_key=f"tf-dedup-{idx}",
        instrument="BTCUSDT",
        timeframe="M15",
        direction=direction,
        strategy_id=strategy_id,
        generation_timestamp_utc=base.isoformat(),
        expiry_timestamp_utc=(base + timedelta(hours=4)).isoformat(),
        candle_timestamp_utc=base.isoformat(),
        entry_ref=50000.0,
        stop_loss=49500.0,
        tp1=50900.0,
        tp2=51500.0,
        risk_reward_tp1=1.8,
        risk_reward_tp2=3.0,
        estimated_fee_bps=10.0,
        estimated_slippage_bps=2.0,
        estimated_funding_bps=0.5,
        estimated_total_cost_bps=12.5,
        estimated_total_cost_r=0.05,
        rank_score=rank_score,
        source_mode=source_mode,
        lifecycle_state=state,
        outcome=outcome,
        realized_r=gross_r,
        realized_net_r=net_r,
        closed_at_utc=(base + timedelta(minutes=hold_m)).isoformat() if outcome != "UNRESOLVED" else None,
        holding_minutes=hold_m if outcome != "UNRESOLVED" else None,
    )


def _mk_candles(n: int = 120) -> list[FuturesCandle]:
    t0 = datetime(2026, 11, 1, tzinfo=UTC)
    out: list[FuturesCandle] = []
    px = 50000.0
    for i in range(n):
        t = t0 + timedelta(hours=i)
        drift = 40.0 if i % 3 != 0 else -55.0
        o = px
        c = px + drift
        h = max(o, c) + 120.0
        l = min(o, c) - 110.0
        px = c
        out.append(
            FuturesCandle(
                symbol="BTCUSDT",
                timeframe="H1",
                open_time_ms=int(t.timestamp() * 1000),
                close_time_ms=int((t + timedelta(hours=1)).timestamp() * 1000) - 1,
                timestamp_utc=t.isoformat(),
                open=o,
                high=h,
                low=l,
                close=c,
                volume=100.0 + i,
                quote_volume=(100.0 + i) * c,
                trades=500,
                taker_buy_base_volume=50.0,
                taker_buy_quote_volume=50.0 * c,
                is_closed=True,
            )
        )
    return out


def test_win_rate_breakeven_ten_view_and_zero_loss_pf() -> None:
    # Exact Phase 3 prompt example: 6 wins, 3 losses, 1 breakeven => 10 resolved, WR=66.67%, profit/10=6.0
    sigs = (
        [_mk_sig(i, outcome="WIN_TP2", gross_r=2.0, net_r=1.9) for i in range(6)]
        + [_mk_sig(10 + i, outcome="LOSS_SL", gross_r=-1.0, net_r=-1.05, state=FuturesSignalLifecycle.SL_HIT) for i in range(3)]
        + [_mk_sig(20, outcome="BREAKEVEN", gross_r=0.0, net_r=0.0, state=FuturesSignalLifecycle.SL_HIT)]
        + [_mk_sig(30, outcome="UNRESOLVED", state=FuturesSignalLifecycle.ACTIVE)]
        + [_mk_sig(31, outcome="EXPIRED", state=FuturesSignalLifecycle.EXPIRED)]
    )
    m = compute_bucket_metrics(sigs)
    assert m["resolved_signals"] == 10
    assert m["wins"] == 6
    assert m["losses"] == 3
    assert m["breakeven"] == 1
    assert m["win_rate_denominator"] == 9
    assert m["win_rate_pct"] == 66.67
    assert m["profitable_per_10"] == 6.0
    assert m["full_10_sample_available"] is True
    assert len(m["completed_groups_of_10"]) == 1
    assert m["profit_factor"] == round((6 * 1.9) / (3 * 1.05), 3)
    assert m["profit_factor_status"] == "DEFINED"

    tv = build_ten_signal_view(sigs)
    assert tv["last_10"]["profitable_per_10"] == 6.0
    assert tv["last_50"]["full_window_available"] is False

    # Zero-loss guard: NEVER return fake 99.0!
    only_win = [_mk_sig(1, outcome="WIN_TP2", gross_r=2.4, net_r=2.3421)]
    mw = compute_bucket_metrics(only_win)
    assert mw["profit_factor"] is None
    assert mw["profit_factor_status"] == PF_NO_LOSSES_LABEL


def test_wilson_ci_and_probability_calibration_gates() -> None:
    lo, hi = wilson_ci_95(3, 4)
    assert lo is not None and hi is not None and 25.0 < lo < 40.0 and 90.0 < hi < 99.0
    assert wilson_ci_95(0, 0) == (None, None)

    # Below 30 resolved trades => UNAVAILABLE
    few = [_mk_sig(i, outcome="WIN_TP2", net_r=1.5) for i in range(10)]
    c_few = calibrate_probability_model(few)
    assert c_few["status"] == "UNAVAILABLE"
    assert c_few["display"] == WIN_PROB_UNAVAILABLE
    assert predict_calibrated_prob(c_few, 80.0) is None

    # 80 synthetic resolved trades where higher rank correlates strongly with win
    synth: list[FuturesSignalRecord] = []
    for i in range(80):
        hi_rank = (i % 5) in (3, 4)
        win = hi_rank if (i % 7 != 0) else (not hi_rank)
        synth.append(
            _mk_sig(
                i,
                outcome="WIN_TP2" if win else "LOSS_SL",
                net_r=1.8 if win else -1.0,
                rank_score=82.0 if hi_rank else 38.0,
                state=FuturesSignalLifecycle.TP2_HIT if win else FuturesSignalLifecycle.SL_HIT,
            )
        )
    c_ok = calibrate_probability_model(synth)
    assert c_ok["status"] == "CALIBRATED"
    assert c_ok["brier_score"] is not None and c_ok["brier_score"] < 0.25
    assert c_ok["log_loss"] is not None
    assert len(c_ok["reliability_diagram"]) >= 1
    p_hi = predict_calibrated_prob(c_ok, 85.0)
    p_lo = predict_calibrated_prob(c_ok, 35.0)
    assert p_hi is not None and p_lo is not None and p_hi > p_lo


def test_strategy_status_classification_isolation() -> None:
    assert classify_strategy_status({"total_signals": 0}, [{"status": "NOT_TESTED_NEEDS_DERIVATIVES"}], requires_derivatives_or_of=True) == "NOT_TESTED_NEEDS_DERIVATIVES"
    assert classify_strategy_status({"total_signals": 2}, [{"status": "INSUFFICIENT_SAMPLE", "oos_trades": 5, "oos_expectancy_r": 0.4}]) == "POSITIVE_BUT_INSUFFICIENT_SAMPLE"
    assert classify_strategy_status({"total_signals": 2}, [{"status": "NEGATIVE_EXPECTANCY", "oos_trades": 20, "oos_expectancy_r": -0.2}]) == "NEGATIVE_EXPECTANCY"
    assert classify_strategy_status({"total_signals": 2}, [{"status": "VALIDATED_OOS", "oos_trades": 25, "oos_expectancy_r": 0.3}]) == "VALIDATED_OOS"


def test_causal_holding_minutes_and_partial_tp_be(tmp_path: Path) -> None:
    sq = SQLiteStore(tmp_path / "test_cf.db")
    sq.initialize()
    store = FuturesSignalStore(sq)
    sig = _mk_sig(1, outcome="UNRESOLVED", state=FuturesSignalLifecycle.ACTIVE)
    sig.candle_timestamp_utc = "2026-12-22T19:45:00+00:00"
    sig.generation_timestamp_utc = "2026-12-22T20:11:00+00:00"  # later than bar open!
    sig.expiry_timestamp_utc = "2026-12-23T04:00:00+00:00"
    sig.entry_ref = 100.0
    sig.stop_loss = 98.0
    sig.tp1 = 102.0  # R:R_tp1 = 1.0 => 0.5*1.0 - 0.5 = 0.0 -> BREAKEVEN
    sig.tp2 = 106.0
    sig.risk_reward_tp1 = 1.0
    sig.risk_reward_tp2 = 3.0
    sig.estimated_total_cost_r = 0.01
    store.upsert_signal(sig, [])

    b1_t = datetime(2026, 12, 22, 20, 0, tzinfo=UTC)
    b2_t = datetime(2026, 12, 22, 20, 15, tzinfo=UTC)
    bars = [
        FuturesCandle(symbol="BTCUSDT", timeframe="M15", open_time_ms=int(b1_t.timestamp()*1000), close_time_ms=int((b1_t+timedelta(minutes=15)).timestamp()*1000)-1, timestamp_utc=b1_t.isoformat(), open=100.0, high=102.5, low=99.0, close=101.5, volume=10, quote_volume=1000, trades=10, taker_buy_base_volume=5, taker_buy_quote_volume=500, is_closed=True),
        FuturesCandle(symbol="BTCUSDT", timeframe="M15", open_time_ms=int(b2_t.timestamp()*1000), close_time_ms=int((b2_t+timedelta(minutes=15)).timestamp()*1000)-1, timestamp_utc=b2_t.isoformat(), open=101.5, high=101.8, low=97.5, close=98.0, volume=10, quote_volume=1000, trades=10, taker_buy_base_volume=5, taker_buy_quote_volume=500, is_closed=True),
    ]
    n_res = store.evaluate_open_signals({("BTCUSDT", "M15"): bars})
    assert n_res == 1
    out = store.get_signal(sig.signal_id)
    assert out is not None
    assert out.outcome == "BREAKEVEN"
    assert out.holding_minutes == 30.0  # 20:00 -> 20:30, NOT clamped 0.0!
    assert out.resolution_source == "BINANCE_FUTURES_CLOSED_CANDLE"
    assert out.partial_tp1_exit_price == 102.0


def test_cleanroom_fincept_quant_and_reflexion_fts5(tmp_path: Path) -> None:
    candles = _mk_candles(120)
    tb = compute_triple_barrier_labels(candles, symbol="BTCUSDT", timeframe="H1")
    assert tb["availability_status"] == "AVAILABLE"
    assert tb["output"]["observations"] > 50
    assert tb["validation_status"] == "RESEARCH_ENRICHMENT_ONLY"

    tr = compute_tail_risk_cvar(candles, symbol="BTCUSDT", timeframe="H1")
    assert tr["availability_status"] == "AVAILABLE"
    assert tr["output"]["bar_cvar_95_pct"] <= tr["output"]["bar_var_95_pct"]

    sq = SQLiteStore(tmp_path / "test_refl.db")
    sq.initialize()
    store = ReflexionLossStore(sq)
    store.record_loss_critique(
        signal_id="TEST_FIXTURE-loss-1",
        symbol="ZECUSDT",
        timeframe="M15",
        strategy_id="CF_VOL_EXPANSION",
        market_regime="BREAKOUT",
        direction="LONG",
        outcome="LOSS_SL",
        net_r=-1.0475,
        mtf_alignment="MIXED",
        deriv_bias="BULLISH",
        rank_score=68.68,
    )
    rows = store.query("ZECUSDT")
    assert len(rows) == 1
    assert "LOSS_SL" in rows[0]["critique"]


def test_backtester_rejects_negative_walkforward_single_tail() -> None:
    """Guard against single-tail OOS overfitting (e.g. ETHUSDT CF_MOMENTUM wf=-0.1176R)."""
    from app.crypto_futures import backtester as bt

    candles = _mk_candles(320)
    # Monkeypatch _simulate_slice: positive base/1.5x OOS tail, but negative combined WF
    orig = bt._simulate_slice
    orig_wf_flag = {"calls": 0}

    def _fake_sim(strat, cs, *, start_idx, end_idx, fee_bps_rt=10.0, slippage_bps_rt=4.0, funding_bps_8h=1.0, params=None, max_hold_bars=48):
        orig_wf_flag["calls"] += 1
        span = end_idx - start_idx
        # WF folds use smaller slices; return losses on WF folds and wins on full 30% OOS tail
        is_oos_tail = start_idx >= int(len(cs) * 0.70) and end_idx == len(cs) - 1 and span >= 80
        net = 0.25 if is_oos_tail else -0.20
        return [{"entry_bar": start_idx, "exit_bar": start_idx + 1, "entry_time": "", "exit_time": "", "direction": "LONG", "outcome": "TP" if net > 0 else "SL", "gross_r": net, "cost_r": 0.01, "net_r": net, "hold_hours": 1.0} for _ in range(20)]

    bt._simulate_slice = _fake_sim  # type: ignore[assignment]
    try:
        res = bt.run_strategy_validation("CF_MOMENTUM", "ETHUSDT", "H1", candles, min_oos_trades=15)
    finally:
        bt._simulate_slice = orig  # type: ignore[assignment]

    assert res["oos_expectancy_r"] == 0.25
    assert res["walk_forward_combined"]["expectancy_r"] == -0.2
    assert res["status"] == "FRAGILE_STRESS"
    assert "walk-forward" in res["reason"].lower()
