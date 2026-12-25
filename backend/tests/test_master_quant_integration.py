"""Integration tests for Py311QuantBridge and Signal Aggregator."""
from __future__ import annotations

import math
from pathlib import Path

from app.crypto_futures.py311_quant_bridge import Py311QuantBridge
from app.crypto_futures.signal_aggregator import (
    aggregate_active_signals,
    compute_event_cluster_id,
)


def test_py311_bridge_fallback_when_missing_env(tmp_path: Path):
    b = Py311QuantBridge(python_exe=tmp_path / "missing_python.exe")
    res = b.health_check()
    assert res["ok"] is False
    assert res["fallback"] is True
    assert res["error"] == "PY311_ENV_OR_WORKER_MISSING"


def test_py311_bridge_health_hrp_and_changepoint():
    b = Py311QuantBridge()
    h = b.health_check()
    assert h["ok"] is True
    assert h["python"].startswith("3.11")
    assert "catboost" in h["versions"]
    assert "pyportfolioopt" in h["versions"]
    assert "ruptures" in h["versions"]

    # Synthetic 3-asset returns
    r_a = [0.001 * ((i % 7) - 3) for i in range(120)]
    r_b = [0.0015 * ((i % 5) - 2) for i in range(120)]
    r_c = [-0.001 * ((i % 6) - 2.5) for i in range(120)]
    hrp = b.portfolio_hrp({"BTCUSDT": r_a, "ETHUSDT": r_b, "BNBUSDT": r_c})
    assert hrp["ok"] is True
    assert math.isclose(sum(hrp["hrp_weights"].values()), 1.0, abs_tol=1e-3)

    # Synthetic regime shift in trailing returns
    series = [0.001 if i % 2 == 0 else -0.001 for i in range(80)] + [0.02 if i % 2 == 0 else -0.02 for i in range(80)]
    cp = b.causal_changepoint(series, min_size=16, penalty=2.0)
    assert cp["ok"] is True
    assert cp["causal_only"] is True
    assert len(cp["changepoints"]) >= 1


def test_signal_aggregator_clusters_and_conflict_wait():
    c1 = compute_event_cluster_id("BTCUSDT", "LONG", "2026-12-23T16:15:00+00:00")
    c2 = compute_event_cluster_id("BTCUSDT", "LONG", "2026-12-23T16:45:00+00:00")
    c3 = compute_event_cluster_id("BTCUSDT", "SHORT", "2026-12-23T16:15:00+00:00")
    assert c1 == c2
    assert c1 != c3

    sigs = [
        {"signal_id": "s1", "instrument": "XMRUSDT", "direction": "SHORT", "lifecycle_state": "ACTIVE", "strategy_id": "CF_TREND_FOLLOWING", "rank_score": 70.0, "candle_timestamp_utc": "2026-12-23T16:00:00Z"},
        {"signal_id": "s2", "instrument": "XMRUSDT", "direction": "SHORT", "lifecycle_state": "ACTIVE", "strategy_id": "CF_MTF_CONFLUENCE", "rank_score": 74.0, "candle_timestamp_utc": "2026-12-23T16:15:00Z"},
        {"signal_id": "s3", "instrument": "XVSUSDT", "direction": "LONG", "lifecycle_state": "ACTIVE", "strategy_id": "CF_MTF_CONFLUENCE", "rank_score": 62.0, "market_regime": "STRONG_UPTREND", "candle_timestamp_utc": "2026-12-23T16:00:00Z"},
        {"signal_id": "s4", "instrument": "XVSUSDT", "direction": "SHORT", "lifecycle_state": "ACTIVE", "strategy_id": "CF_MOMENTUM", "rank_score": 48.0, "market_regime": "STRONG_UPTREND", "candle_timestamp_utc": "2026-12-23T16:00:00Z"},
    ]
    agg = aggregate_active_signals(sigs)
    assert agg["raw_active_directional"] == 4
    assert agg["unique_symbols"] == 2
    assert agg["duplicate_opinions_collapsed"] == 2
    assert agg["conflict_count"] == 1
    xvs = [r for r in agg["resolved_opportunities"] if r["symbol"] == "XVSUSDT"][0]
    assert xvs["resolved_direction"] == "WAIT"
    xmr = [r for r in agg["resolved_opportunities"] if r["symbol"] == "XMRUSDT"][0]
    assert xmr["resolved_direction"] == "SHORT"
    assert xmr["best_signal_id"] == "s2"
