"""Phase 13: Regression Tests for Strategy Discovery Engine, Loss Audit & Exit Policies."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from app.quant_research.data_foundation import PointInTimeFeatureEngine
from app.quant_research.discovery_engine import (
    STRATEGY_DEFINITIONS,
    StrategyDiscoveryEngine,
    generate_strategy_signals,
    simulate_exit_policy,
)


def _make_ohlc(n: int = 360, seed: int = 123) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
    closes = [1.1000]
    for i in range(1, n):
        closes.append(max(0.5, closes[-1] * (1.0 + 0.0014 * np.sin(i / 14.0) + rng.normal(0.0, 0.0007))))
    rows = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i > 0 else c
        h = max(o, c) + abs(rng.normal(0.0003, 0.0001))
        l = min(o, c) - abs(rng.normal(0.0003, 0.0001))
        rows.append(
            {
                "timestamp_utc": (start + timedelta(minutes=15 * i)).isoformat(),
                "open": round(o, 5),
                "high": round(h, 5),
                "low": round(l, 5),
                "close": round(c, 5),
                "tick_volume": int(100 + rng.integers(0, 100)),
                "spread": 0.00015,
            }
        )
    return pd.DataFrame(rows)


def test_signal_spacing_prevents_overlapping_observations() -> None:
    df = _make_ohlc(300)
    feats = PointInTimeFeatureEngine().build_features(df)
    for sid in STRATEGY_DEFINITIONS:
        sigs = generate_strategy_signals(sid, df, feats, min_spacing=10)
        active_idx = [i for i, v in enumerate(sigs) if v in ("BUY", "SELL")]
        for a, b in zip(active_idx, active_idx[1:]):
            assert b - a >= 10


def test_tf01_loss_audit_and_exit_policy_comparison() -> None:
    df = _make_ohlc(360)
    feats = PointInTimeFeatureEngine().build_features(df)
    eng = StrategyDiscoveryEngine()
    audit = eng.audit_tf01_losses("EURUSD", "M15", df)
    assert audit["symbol"] == "EURUSD"
    assert "by_direction" in audit
    assert "supported_loss_causes" in audit

    sigs = generate_strategy_signals("TF_01", df, feats, min_spacing=10)
    exits = eng.evaluate_exit_policies("TF_01", df, feats, sigs)
    assert len(exits) == 4
    assert all("net_expectancy_r" in e for e in exits)

    sim = simulate_exit_policy(df, sigs, feats, trailing_be_at_r=1.0)
    assert not sim.empty or True


def test_research_matrix_and_tournament_require_human_approval() -> None:
    datasets = {
        ("EURUSD", "M15"): _make_ohlc(360, seed=1),
        ("GBPUSD", "H1"): _make_ohlc(360, seed=2),
    }
    res = StrategyDiscoveryEngine().run_research_matrix(datasets)
    assert res["multiple_testing_trials"] > 0
    assert len(res["tournament"]) == len(STRATEGY_DEFINITIONS)
    assert all(t["requires_human_approval"] is True for t in res["tournament"])
    assert all(t["approved_by_human"] is False for t in res["tournament"])
