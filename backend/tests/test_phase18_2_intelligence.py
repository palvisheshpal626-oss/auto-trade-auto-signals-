"""Phase 18.2 Automated Tests (isolated TEST_FIXTURE data; live DBs untouched)."""

from __future__ import annotations

import datetime
import math
import random
import warnings
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.crypto_futures.backtester import run_strategy_validation
from app.crypto_futures.coverage_scheduler import CryptoCoverageScheduler
from app.crypto_futures.fast_backtester import (
    ResearchJobStore,
    precompute_causal_features,
    run_feature_ablation,
    run_strategy_validation_fast,
)
from app.crypto_futures.fincept_quant_adapter import (
    compute_cross_asset_factors,
    compute_distribution_moments,
)
from app.crypto_futures.models import FuturesCandle
from app.crypto_futures.strategies import STRATEGY_REGISTRY, STRATEGY_V2_RESEARCH_PARAMS
from app.intelligence.chart_ta.indicators import IndicatorEngine
from app.persistence.sqlite_store import SQLiteStore


def _make_candles(n: int = 350, *, seed: int = 42, flat: bool = False, zero_vol: bool = False, symbol: str = "TEST_FIXTURE") -> list[FuturesCandle]:
    rng = random.Random(seed)
    px = 100.0
    t0 = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
    out: list[FuturesCandle] = []
    for i in range(n):
        o = px
        c = px if flat else px * math.exp(rng.gauss(0.0002, 0.009))
        h = px if flat else max(o, c) * (1.0 + abs(rng.gauss(0, 0.004)))
        l = px if flat else min(o, c) * (1.0 - abs(rng.gauss(0, 0.004)))
        v = 0.0 if zero_vol else max(1.0, rng.gauss(500.0, 120.0))
        ts = t0 + datetime.timedelta(hours=i)
        out.append(FuturesCandle(
            symbol=symbol, timeframe="H1",
            open_time_ms=int(ts.timestamp() * 1000),
            close_time_ms=int((ts.timestamp() + 3599) * 1000),
            timestamp_utc=ts.isoformat(),
            open=o, high=h, low=l, close=c,
            volume=v, quote_volume=v * c, trades=50,
            taker_buy_base_volume=v * 0.5, taker_buy_quote_volume=v * c * 0.5,
            is_closed=True,
        ))
        px = c
    return out


def test_rsi_no_divide_by_zero_warning_on_flat_and_monotonic() -> None:
    now = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
    # Strictly rising (avg_l == 0) + flat (avg_g == avg_l == 0)
    for prices in ([100.0] * 40, [100.0 + i for i in range(40)]):
        ohlcv = [
            SimpleNamespace(
                symbol="TEST_FIXTURE",
                timeframe="H1",
                timestamp_utc=now + datetime.timedelta(hours=i),
                open=p, high=p, low=p, close=p, tick_volume=0, real_volume=0,
            )
            for i, p in enumerate(prices)
        ]
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            res = IndicatorEngine().calculate(ohlcv, "RSI", {"period": 14})
        div_warns = [w for w in caught if "divide by zero" in str(w.message).lower() or "invalid value" in str(w.message).lower()]
        assert not div_warns, f"Unexpected numpy warning: {[str(w.message) for w in div_warns]}"
        assert res is not None


def test_coverage_scheduler_sweeps_entire_universe_and_persists(tmp_path: Path) -> None:
    db = SQLiteStore(tmp_path / "cov_test.db")
    db.initialize()
    sched = CryptoCoverageScheduler(db, coverage_window_sec=3600.0, rate_limit_soft_cap=100)
    universe = [
        SimpleNamespace(symbol=f"SYM{i:02d}USDT", liquidity_score=100.0 - i, liquidity_tier=SimpleNamespace(value="TIER_1" if i < 3 else "TIER_3"))
        for i in range(15)
    ]

    # Rate-limit soft cap throttle
    throttled = sched.select_next_batch(universe, batch_size=5, priority_slots=2, used_weight_1m=120)
    assert throttled["rate_limit_throttled"] is True
    assert throttled["symbols"] == []

    # Progressively sweep all 15 symbols without starving SYM14USDT
    seen: set[str] = set()
    for _ in range(6):
        b = sched.select_next_batch(universe, batch_size=5, priority_slots=2, used_weight_1m=10)
        assert len(b["symbols"]) == 5
        for sym in b["symbols"]:
            sched.record_symbol_result(sym, status="OK", duration_ms=120.0)
            seen.add(sym)
        sched.record_cycle_complete(scanned_ok=5, scanned_failed=0)
    assert seen == {u.symbol for u in universe}

    # Restart recovery check
    restarted = CryptoCoverageScheduler(SQLiteStore(tmp_path / "cov_test.db"), coverage_window_sec=3600.0)
    st = restarted.status(universe)
    assert st["unique_analyzed_window"] == 15
    assert st["coverage_pct"] == 100.0
    assert st["full_coverage_claimed"] is True
    assert st["cycle_count"] == 6

    # Circuit breaker check
    for _ in range(5):
        restarted.record_cycle_complete(scanned_ok=0, scanned_failed=3)
    assert restarted.is_circuit_open() is True
    blocked = restarted.select_next_batch(universe, batch_size=5, used_weight_1m=0)
    assert blocked["circuit_open"] is True
    assert blocked["symbols"] == []


def test_fast_backtester_equivalence_and_research_store(tmp_path: Path) -> None:
    candles = _make_candles(360, seed=99)
    feats = precompute_causal_features(candles)
    for sid in ("CF_TREND_FOLLOWING", "CF_MOMENTUM", "CF_BREAKOUT_RETEST", "CF_MEAN_REVERSION", "CF_VOL_EXPANSION", "CF_PULLBACK_CONTINUATION", "CF_RANGE_TRADING"):
        r_old = run_strategy_validation(sid, "TEST_FIXTURE", "H1", candles)
        r_new = run_strategy_validation_fast(sid, "TEST_FIXTURE", "H1", candles, feats=feats)
        assert r_old["oos_trades"] == r_new["oos_trades"], f"{sid} trade count mismatch"
        assert r_old["oos_expectancy_r"] == r_new["oos_expectancy_r"], f"{sid} expectancy mismatch"
        assert r_old["status"] == r_new["status"], f"{sid} status mismatch"

    # Versioned validation history preserves both v1.0.0 and v2.0.0
    db = SQLiteStore(tmp_path / "res_test.db")
    db.initialize()
    rs = ResearchJobStore(db)
    v1 = run_strategy_validation_fast("CF_TREND_FOLLOWING", "TEST_FIXTURE", "H1", candles, feats=feats, strategy_version="1.0.0")
    v2 = run_strategy_validation_fast("CF_TREND_FOLLOWING", "TEST_FIXTURE", "H1", candles, feats=feats, params_override=STRATEGY_V2_RESEARCH_PARAMS["CF_TREND_FOLLOWING"], strategy_version="2.0.0")
    rs.append_validation_history(v1)
    rs.append_validation_history(v2)
    hist = rs.list_validation_history(strategy_id="CF_TREND_FOLLOWING", symbol="TEST_FIXTURE", timeframe="H1")
    assert len(hist) == 2
    assert {h["strategy_version"] for h in hist} == {"1.0.0", "2.0.0"}

    # Feature ablation returns MODEL A..F without modifying baseline
    abl = run_feature_ablation("CF_TREND_FOLLOWING", "TEST_FIXTURE", "H1", candles)
    assert len(abl) == 5
    assert abl[0]["classification"] == "BASELINE"
    rs.save_ablations(abl)
    assert len(rs.list_ablations(limit=20)) == 5


def test_v2_research_params_meet_authoritative_min_rr_without_altering_v1() -> None:
    assert len(STRATEGY_V2_RESEARCH_PARAMS) == 10
    for sid, v2p in STRATEGY_V2_RESEARCH_PARAMS.items():
        assert v2p["tp1_r"] >= 1.80, f"{sid} v2 tp1_r {v2p['tp1_r']} < 1.80"
        assert sid in STRATEGY_REGISTRY
        assert STRATEGY_REGISTRY[sid].version == "1.0.0"  # v1 untouched


def test_fincept_new_cleanroom_modules_distribution_and_cross_asset() -> None:
    c1 = _make_candles(120, seed=1, symbol="BTCUSDT")
    c2 = _make_candles(120, seed=2, symbol="ETHUSDT")
    dist = compute_distribution_moments(c1, symbol="BTCUSDT", timeframe="H1")
    assert dist["availability_status"] == "AVAILABLE"
    assert "skewness" in dist["output"]
    assert "excess_kurtosis" in dist["output"]
    assert "cornish_fisher_var_95_pct" in dist["output"]

    cross = compute_cross_asset_factors({"BTCUSDT": c1, "ETHUSDT": c2}, timeframe="H1")
    assert cross["availability_status"] == "AVAILABLE"
    assert cross["output"]["symbols"] == ["BTCUSDT", "ETHUSDT"]
    assert -1.0 <= cross["output"]["avg_pairwise_corr"] <= 1.0


def test_signal_conflict_summary_preserves_both_records(tmp_path: Path) -> None:
    from app.crypto_futures.engine import CryptoFuturesEngine
    from app.crypto_futures.models import FuturesSignalDirection, FuturesSignalLifecycle, FuturesSignalRecord, SignalTransitionRecord
    from app.crypto_futures.signal_store import FuturesSignalStore

    db = SQLiteStore(tmp_path / "conf_test.db")
    db.initialize()
    store = FuturesSignalStore(db)
    store.ensure_schema()
    now = datetime.datetime.now(datetime.UTC)
    for sid, direc, strat, score in [
        ("cfs-t-l", FuturesSignalDirection.LONG, "CF_MOMENTUM", 60.0),
        ("cfs-t-s", FuturesSignalDirection.SHORT, "CF_TREND_FOLLOWING", 75.0),
    ]:
        rec = FuturesSignalRecord(
            signal_id=sid, dedup_key=f"dd-{sid}", instrument="HOMEUSDT",
            timeframe="M15", direction=direc, strategy_id=strat,
            generation_timestamp_utc=now.isoformat(),
            expiry_timestamp_utc=(now + datetime.timedelta(hours=4)).isoformat(),
            candle_timestamp_utc=now.isoformat(),
            lifecycle_state=FuturesSignalLifecycle.ACTIVE,
            rank_score=score,
            transitions=[SignalTransitionRecord(from_state=None, to_state="ACTIVE", timestamp_utc=now.isoformat(), reason="TEST_FIXTURE")],
        )
        store.upsert_signal(rec, rec.transitions)

    eng = object.__new__(CryptoFuturesEngine)
    eng.store = store
    cs = eng.conflict_summary()
    assert cs["total_conflicts"] == 1
    assert cs["same_tf_conflicts"] == 1
    assert cs["conflicts"][0]["resolution_policy"] == "PRESERVE_BOTH_BLOCK_QUALIFICATION"
    assert len(store.list_signals(limit=10)) == 2  # Both records preserved
