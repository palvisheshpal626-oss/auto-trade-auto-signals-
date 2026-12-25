"""Unit tests for Phase 19.1 Crypto Futures Intelligence & Research modules."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from app.crypto_futures.coverage_scheduler import CryptoCoverageScheduler
from app.crypto_futures.market_intelligence import (
    analyze_derivatives_context,
    classify_regime_v2,
    compute_market_breadth,
    detect_false_breakouts,
    detect_smc_structures,
)
from app.crypto_futures.models import FuturesCandle
from app.crypto_futures.research_19_1 import _block_bootstrap_mc, _direction_metrics, _wilson_ci
from app.persistence.sqlite_store import SQLiteStore


def _make_candles(n: int = 160, drift: float = 0.002, vol: float = 0.008, seed: int = 7) -> list[FuturesCandle]:
    rng = np.random.default_rng(seed)
    t0 = datetime(2026, 6, 1, tzinfo=UTC)
    px = 100.0
    out: list[FuturesCandle] = []
    for i in range(n):
        ret = drift + float(rng.normal(0.0, vol))
        o = px
        c = max(1.0, o * (1.0 + ret))
        hi = max(o, c) * (1.0 + abs(float(rng.normal(0.0, vol * 0.6))))
        lo = min(o, c) * (1.0 - abs(float(rng.normal(0.0, vol * 0.6))))
        dt = t0 + timedelta(hours=i)
        out.append(
            FuturesCandle(
                symbol="BTCUSDT",
                timeframe="H1",
                open_time_ms=int(dt.timestamp() * 1000),
                close_time_ms=int((dt + timedelta(hours=1)).timestamp() * 1000) - 1,
                timestamp_utc=dt.isoformat(),
                open=o,
                high=hi,
                low=lo,
                close=c,
                volume=float(1000.0 + rng.uniform(0, 600)),
                quote_volume=float(100000.0 + rng.uniform(0, 60000)),
                trades=500,
                taker_buy_base_volume=600.0,
                taker_buy_quote_volume=60000.0,
                is_closed=True,
                provider="test_fixture",
            )
        )
        px = c
    return out


def test_coverage_stage_a_screen_and_rate_limit(tmp_path: Path) -> None:
    sq = SQLiteStore(tmp_path / "test_cov.db")
    sched = CryptoCoverageScheduler(sq)
    res = sched.save_universe_screen([
        {
            "symbol": "BTCUSDT",
            "screen_id": "scr-test",
            "last_price": 95000.0,
            "price_change_24h_pct": 2.5,
            "quote_volume_24h": 5_000_000_000.0,
            "funding_rate": 0.0001,
            "liquidity_tier": "TIER_1",
        },
        {
            "symbol": "ETHUSDT",
            "screen_id": "scr-test",
            "last_price": 3200.0,
            "price_change_24h_pct": 1.2,
            "quote_volume_24h": 2_000_000_000.0,
            "funding_rate": 0.00005,
            "liquidity_tier": "TIER_1",
        },
    ])
    assert res["saved"] == 2
    rows = sched.get_universe_screen()
    assert len(rows) == 2
    assert rows[0]["symbol"] == "BTCUSDT"

    st = sched.status({"BTCUSDT": object(), "ETHUSDT": object(), "SOLUSDT": object()})
    assert st["stage_a_screened_count"] == 2
    assert st["stage_a_screen_pct"] == 66.67
    assert st["full_coverage_claimed"] is False

    rl = sched.record_rate_limit_hit(status_code=429, retry_after_sec=45.0)
    assert rl["cooldown_sec"] >= 45.0
    assert sched.is_circuit_open() is True


def test_regime_v2_causal_and_insufficient_guard() -> None:
    short = _make_candles(30)
    assert classify_regime_v2(short)["regime"] == "UNCERTAIN"
    candles = _make_candles(180, drift=0.004, vol=0.006, seed=11)
    r = classify_regime_v2(candles)
    assert r["model_version"] == "cf-regime-v2.0.0-causal"
    assert 0.0 <= r["confidence"] <= 1.0
    assert isinstance(r["supporting_observations"], list)
    assert isinstance(r["blocked_strategies"], list)


def test_false_breakout_and_non_repainting_smc() -> None:
    candles = _make_candles(220, drift=0.001, vol=0.01, seed=21)
    fb = detect_false_breakouts(candles)
    assert fb["status"] == "EVALUATED"
    assert fb["breakouts_total"] == fb["flagged_false_count"] + fb["passed_count"]

    smc = detect_smc_structures(candles, pivot_lag=3)
    assert smc["status"] == "CAUSAL_NON_REPAINTING"
    assert smc["pivot_lag_bars"] == 3
    for s in smc["recent"]:
        # Confirmation timestamp must ALWAYS be >= pivot timestamp (never repainting!)
        assert s["confirmed_ts"] >= s["pivot_ts"]


def test_derivatives_honest_fallback_and_breadth() -> None:
    ins = analyze_derivatives_context(funding_rates=[0.0001], oi_values=[100.0])
    assert ins["status"] == "NOT_TESTED_NEEDS_DERIVATIVES"

    av = analyze_derivatives_context(
        funding_rates=[0.0001 * i for i in range(1, 15)],
        oi_values=[100.0, 105.0],
        price_change_pct=1.5,
        mark_price=100.2,
        index_price=100.0,
    )
    assert av["status"] == "AVAILABLE_RESEARCH_ONLY"
    assert av["price_oi_quadrant"] == "PRICE_UP_OI_UP"
    assert av["basis_bps"] == 20.0

    br = compute_market_breadth([
        {"symbol": "BTCUSDT", "price_change_24h_pct": 2.0, "quote_volume_24h": 1e9, "funding_rate": 0.0001},
        {"symbol": "ETHUSDT", "price_change_24h_pct": 2.5, "quote_volume_24h": 5e8, "funding_rate": 0.0002},
        {"symbol": "SOLUSDT", "price_change_24h_pct": 4.0, "quote_volume_24h": 3e8, "funding_rate": 0.0003},
    ])
    assert br["market_state"] == "MARKET_WIDE_BULLISH"
    assert br["top_rs_vs_btc"][0]["symbol"] == "SOLUSDT"


def test_direction_metrics_wilson_and_block_bootstrap() -> None:
    lo, hi = _wilson_ci(5, 11)
    assert 20.0 < lo < 25.0 and 70.0 < hi < 74.0

    trades = [{"direction": "LONG", "net_r": 1.8 if i % 2 == 0 else -1.0, "hold_hours": 2.0} for i in range(20)]
    dm = _direction_metrics(trades, "LONG")
    assert dm["status"] == "LONG_VALIDATED"
    assert _direction_metrics(trades, "SHORT")["status"] == "INSUFFICIENT_SAMPLE"

    mc = _block_bootstrap_mc([float(t["net_r"]) for t in trades], n_sims=100, block_size=3, seed=5)
    assert mc["status"] == "SIMULATED"
    assert mc["p95_max_dd_r"] >= mc["median_max_dd_r"]
