"""Acceptance tests for QuantResearchEngine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import numpy as np

from app.quant_research.engine import QuantResearchEngine
from app.quant_research.models import (
    AdaptiveSizingRequest,
    EdgeDiscoveryRequest,
    PurgedCVRequest,
    RiskOfRuinRequest,
)
from app.strategies.library import meanrev_flow_fib, trend_scalp_breakout
from app.strategies.registry import StrategyRegistry


def _synthetic_bars(n: int = 320, seed: int = 7) -> list[dict]:
    rng = np.random.default_rng(seed)
    px = 1.0800
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    bars = []
    for i in range(n):
        ret = rng.normal(0.0001, 0.0012)
        o = px
        c = max(0.5, o * (1.0 + ret))
        h = max(o, c) + abs(rng.normal(0.0, 0.0005))
        lo = min(o, c) - abs(rng.normal(0.0, 0.0005))
        bars.append(
            {
                "timestamp_utc": (t0 + timedelta(hours=i)).isoformat(),
                "open": round(o, 5),
                "high": round(h, 5),
                "low": round(lo, 5),
                "close": round(c, 5),
                "tick_volume": 120.0,
            }
        )
        px = c
    return bars


def _mock_services(bars: list[dict], closed_trades=None):
    reg = StrategyRegistry()
    for mod in (trend_scalp_breakout, meanrev_flow_fib):
        if hasattr(mod, "get_strategies"):
            for s in mod.get_strategies():
                reg.register(s)
    mt5_mock = SimpleNamespace(
        get_account_info=lambda: {"equity": 10000.0, "balance": 10000.0, "currency": "USD"},
        symbol_info=lambda sym: {
            "trade_tick_size": 0.00001,
            "trade_tick_value": 1.0,
            "volume_min": 0.01,
            "volume_max": 50.0,
            "volume_step": 0.01,
        },
    )
    return SimpleNamespace(
        chart_ta=SimpleNamespace(get_candles=lambda sym, tf, count=300: bars[-count:]),
        strategies=SimpleNamespace(registry=reg),
        backtest_lab=SimpleNamespace(cached_runs=[]),
        mt5=mt5_mock,
        execution=SimpleNamespace(
            orders={},
            trades=closed_trades or [],
            positions={},
            mt5=mt5_mock,
        ),
        sqlite=None,
    )


def test_edge_discovery_purged_cv_and_shadow_tournament():
    bars = _synthetic_bars(320)
    svcs = _mock_services(bars)
    qr = QuantResearchEngine(svcs)

    ed = qr.run_edge_discovery(
        EdgeDiscoveryRequest(
            symbols=["EURUSD"], timeframes=["H1"], strategy_ids=["TF_01", "MR_01"], bars_count=300
        )
    )
    assert ed.total_tested == 2
    assert len(ed.candidates) == 2

    cv = qr.run_purged_cv(
        PurgedCVRequest(
            symbol="EURUSD",
            timeframe="H1",
            strategy_id="TF_01",
            folds=3,
            embargo_bars=10,
            bars_count=300,
        )
    )
    assert len(cv.folds) >= 1
    assert len(cv.cost_stress_results) == 3

    trn = qr.run_shadow_tournament("EURUSD", "H1", ["TF_01", "MR_01"])
    assert len(trn.entries) == 2
    assert trn.entries[0].rank == 1


def test_risk_of_ruin_reproducibility_drift_and_adaptive_sizing():
    bars = _synthetic_bars(200)
    now = datetime.now(UTC)
    losing_trades = [
        SimpleNamespace(
            trade_id=f"lt{i}",
            symbol="EURUSD",
            asset_class="FOREX",
            strategy_id="TF_01",
            timeframe="M15",
            regime="RANGING",
            session="OPEN",
            realized_pnl=-60.0,
            commission=1.0,
            swap=0.0,
            spread_cost=1.0,
            slippage_cost=0.5,
            risk_amount=100.0,
            holding_seconds=300,
            closed_at_utc=now,
        )
        for i in range(14)
    ]
    svcs = _mock_services(bars, closed_trades=losing_trades)
    qr = QuantResearchEngine(svcs)

    # Reproducibility check
    r1 = qr.run_risk_of_ruin(RiskOfRuinRequest(seed=42, simulations=200, trades_horizon=100))
    r2 = qr.run_risk_of_ruin(RiskOfRuinRequest(seed=42, simulations=200, trades_horizon=100))
    assert r1.prob_dd_20pct == r2.prob_dd_20pct
    assert r1.expected_max_losing_streak == r2.expected_max_losing_streak

    # Drift detection auto-suspends deteriorating strategy
    drift = qr.evaluate_drift("MT5_DEMO")
    assert "TF_01" in drift.suspended_strategies
    assert qr.is_strategy_suspended("TF_01")[0] is True
    assert qr.revalidate_strategy("TF_01") is True
    assert qr.is_strategy_suspended("TF_01")[0] is False

    # Adaptive sizing bounded fractional Kelly
    sz = qr.compute_adaptive_size(
        AdaptiveSizingRequest(
            symbol="EURUSD",
            direction="BUY",
            entry_price=1.0850,
            stop_loss=1.0800,
            win_rate_estimate=0.55,
            reward_risk_ratio=2.0,
            model_uncertainty=0.3,
            max_risk_pct=1.0,
        )
    )
    assert sz.approved is True
    assert sz.effective_risk_pct <= 1.0

    # Execution cost-vs-edge gate blocks excessive spread
    ok_cost, _ = qr.check_execution_cost_edge("EURUSD", 80.0, 200.0, 100.0)
    assert ok_cost is False
