"""Automated verification suite for Phase 10: M15 Backtesting Lab."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.research.cost_engine import TransactionCostEngine
from app.research.models import (
    BacktestConfig,
    BacktestStatus,
    DirectionMode,
    SlippageScenario,
    TransactionCostConfig,
)
from app.research.validation import MonteCarloEngine


def _make_candles(
    count: int = 320,
    symbol: str = "EURUSD",
    timeframe: str = "H1",
    seed: int = 123,
) -> list[dict[str, Any]]:
    rng = np.random.default_rng(seed)
    start = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    price = 1.0800
    candles: list[dict[str, Any]] = []
    for i in range(count):
        # Oscillating trend regime so crossover & momentum strategies generate trades
        drift = 0.00055 * np.sin(i / 14.0) + rng.normal(0.0, 0.0007)
        o = price
        c = max(0.5, o + drift)
        h = max(o, c) + abs(float(rng.normal(0.0, 0.0004)))
        low = min(o, c) - abs(float(rng.normal(0.0, 0.0004)))
        candles.append(
            {
                "symbol": symbol,
                "timeframe": timeframe,
                "timestamp_utc": (start + timedelta(hours=i)).isoformat(),
                "open": round(o, 5),
                "high": round(h, 5),
                "low": round(low, 5),
                "close": round(c, 5),
                "tick_volume": float(int(rng.integers(80, 500))),
                "real_volume": 0.0,
                "data_source": "SYNTHETIC_TEST",
            }
        )
        price = c
    return candles


def test_transaction_cost_engine_and_intrabar_rule() -> None:
    ce = TransactionCostEngine()
    cfg_norm = TransactionCostConfig(
        spread_points=12.0,
        commission_per_lot=7.0,
        slippage_scenario=SlippageScenario.NORMAL,
        swap_long_points=-5.0,
    )
    cfg_sev = cfg_norm.model_copy(update={"slippage_scenario": SlippageScenario.SEVERE})

    c_norm = ce.calculate_trade_costs(
        direction="BUY",
        lot_size=0.5,
        entry_time_utc="2025-01-01T10:00:00+00:00",
        exit_time_utc="2025-01-03T10:00:00+00:00",
        cfg=cfg_norm,
    )
    c_sev = ce.calculate_trade_costs(
        direction="BUY",
        lot_size=0.5,
        entry_time_utc="2025-01-01T10:00:00+00:00",
        exit_time_utc="2025-01-03T10:00:00+00:00",
        cfg=cfg_sev,
    )
    assert c_norm["spread_cost"] > 0
    assert c_norm["commission_cost"] == pytest.approx(3.5)
    assert c_norm["swap_cost"] > 0
    assert c_sev["slippage_cost"] > c_norm["slippage_cost"]

    # Conservative intrabar rule: if both SL and TP hit in one bar, SL wins
    reason, px, cons = ce.resolve_intrabar_sl_tp(
        direction="BUY",
        bar_high=1.1000,
        bar_low=1.0700,
        sl_price=1.0750,
        tp_price=1.0950,
    )
    assert reason == "SL"
    assert px == 1.0750
    assert cons is True


def test_monte_carlo_reproducibility() -> None:
    from app.research.models import TradeRecord

    trades = [
        TradeRecord(
            trade_id=f"t{i}",
            strategy_id="TF_01",
            symbol="EURUSD",
            timeframe="H1",
            direction="BUY",
            entry_time_utc="2025-01-01T00:00:00+00:00",
            exit_time_utc="2025-01-01T02:00:00+00:00",
            entry_price=1.08,
            exit_price=1.082 if i % 3 != 0 else 1.078,
            lot_size=0.1,
            gross_pnl=20.0 if i % 3 != 0 else -18.0,
            spread_cost=1.2,
            commission_cost=0.7,
            slippage_cost=0.4,
            swap_cost=0.0,
            net_pnl=17.7 if i % 3 != 0 else -20.3,
            pnl_pct=0.17,
            r_multiple=1.0 if i % 3 != 0 else -1.0,
            exit_reason="TP" if i % 3 != 0 else "SL",
        )
        for i in range(25)
    ]
    mc = MonteCarloEngine()
    r1 = mc.simulate(trades, initial_balance=10_000.0, simulations=100, seed=42)
    r2 = mc.simulate(trades, initial_balance=10_000.0, simulations=100, seed=42)
    assert r1.median_net_profit == r2.median_net_profit
    assert r1.p95_max_dd_pct == r2.p95_max_dd_pct
    assert len(r1.equity_percentile_bands["p50"]) > 0
    assert r1.cost_stress_net_profit < sum(t.net_pnl for t in trades)


def test_m15_end_to_end_backtest_validation_and_api() -> None:
    app = create_app()
    with TestClient(app) as client:
        candles = _make_candles(count=320, symbol="EURUSD", timeframe="H1")

        # 1. Sync dataset to DuckDB/Parquet
        sync_resp = client.post(
            "/api/v1/backtesting/datasets/sync",
            json={"symbol": "EURUSD", "timeframe": "H1", "bar_count": 320, "candles": candles},
        )
        assert sync_resp.status_code == 200
        ds = sync_resp.json()
        assert ds["bar_count"] == 320
        assert ds["quality"]["is_valid"] is True

        # 2. Invalid/insufficient data -> INCOMPLETE (never fabricates bars)
        bad_candles = _make_candles(count=20, symbol="EURUSD", timeframe="H1")
        inc_resp = client.post(
            "/api/v1/backtesting/run",
            json={
                "async_mode": False,
                "candles": bad_candles,
                "config": {
                    "strategy_id": "TF_01",
                    "symbol": "EURUSD",
                    "timeframe": "H1",
                },
            },
        )
        assert inc_resp.status_code == 200
        assert inc_resp.json()["status"] == BacktestStatus.INCOMPLETE.value

        # 3. Full synchronous M15 backtest with Walk-Forward + Monte Carlo + VectorBT
        run_resp = client.post(
            "/api/v1/backtesting/run",
            json={
                "async_mode": False,
                "candles": candles,
                "config": {
                    "strategy_id": "TF_01",
                    "symbol": "EURUSD",
                    "timeframe": "H1",
                    "bar_count": 320,
                    "initial_balance": 10000.0,
                    "direction_mode": DirectionMode.LONG_SHORT.value,
                    "stop_loss_pips": 25.0,
                    "take_profit_pips": 50.0,
                    "trailing_stop_pips": 20.0,
                    "break_even_trigger_pips": 15.0,
                    "walk_forward_enabled": True,
                    "wf_folds": 3,
                    "monte_carlo_enabled": True,
                    "mc_simulations": 100,
                    "mc_seed": 42,
                },
            },
        )
        assert run_resp.status_code == 200
        run = run_resp.json()
        assert run["status"] == BacktestStatus.COMPLETED.value
        run_id = run["run_id"]
        assert run["metrics"]["total_trades"] > 0
        assert "win_rate" in run["metrics"]
        assert "profit_factor" in run["metrics"]
        assert "sharpe_ratio" in run["metrics"]
        assert "sortino_ratio" in run["metrics"]
        assert "recovery_factor" in run["metrics"]
        assert "average_risk_to_reward" in run["metrics"]
        assert run["cost_breakdown"]["total_transaction_cost"] > 0
        assert run["vectorbt_stats"]

        # Chronological Walk-Forward check: no lookahead
        wf = run["walk_forward"]
        assert wf is not None
        assert len(wf["folds"]) >= 2
        for f in wf["folds"]:
            assert f["train_end_utc"] <= f["test_start_utc"]

        # Never auto-promote to LIVE_APPROVED
        assert run["validation_summary"] is not None
        assert run["validation_summary"]["eligibility_note"] != "LIVE_APPROVED"

        # 4. Verify all sub-endpoints & exports
        assert client.get("/api/v1/backtesting/status").status_code == 200
        assert client.get("/api/v1/backtesting/datasets").status_code == 200
        assert client.get("/api/v1/backtesting/runs").status_code == 200
        assert client.get(f"/api/v1/backtesting/runs/{run_id}").status_code == 200
        assert client.get(f"/api/v1/backtesting/runs/{run_id}/trades").status_code == 200
        assert client.get(f"/api/v1/backtesting/runs/{run_id}/equity").status_code == 200
        assert client.get(f"/api/v1/backtesting/runs/{run_id}/walk-forward").status_code == 200
        assert client.get(f"/api/v1/backtesting/runs/{run_id}/monte-carlo").status_code == 200
        assert client.get(f"/api/v1/backtesting/runs/{run_id}/export/json").status_code == 200
        csv_res = client.get(f"/api/v1/backtesting/runs/{run_id}/export/csv")
        assert csv_res.status_code == 200
        assert "trade_id,strategy_id" in csv_res.text

        cmp_res = client.post("/api/v1/backtesting/compare", json={"run_ids": [run_id]})
        assert cmp_res.status_code == 200
        assert len(cmp_res.json()) == 1

        val_res = client.get("/api/v1/backtesting/validations")
        assert val_res.status_code == 200
        assert len(val_res.json()) >= 1

        mt5_res = client.get("/api/v1/backtesting/mt5-tester/status")
        assert mt5_res.status_code == 200
        assert mt5_res.json()["automated_execution_supported"] is False


@pytest.mark.asyncio
async def test_m15_batch_multi_symbol_and_mtf() -> None:
    app = create_app()
    with TestClient(app) as client:
        lab = client.app.state.services.backtest_lab
        candles_eu_h1 = _make_candles(200, "EURUSD", "H1", seed=11)
        candles_gb_h4 = _make_candles(200, "GBPUSD", "H4", seed=22)

        cfg = BacktestConfig(
            strategy_id="TF_01",
            strategy_ids=["TF_01", "TF_07"],
            symbol="EURUSD",
            symbols=["EURUSD", "GBPUSD"],
            timeframe="H1",
            timeframes=["H1", "H4"],
            bar_count=200,
            walk_forward_enabled=False,
            monte_carlo_enabled=False,
        )
        candles_map = {
            ("EURUSD", "H1"): candles_eu_h1,
            ("EURUSD", "H4"): candles_eu_h1,
            ("GBPUSD", "H1"): candles_gb_h4,
            ("GBPUSD", "H4"): candles_gb_h4,
        }
        batch = await lab.run_batch_backtest(cfg, provided_candles_map=candles_map)
        assert batch.total_runs == 8
        assert batch.completed_runs == 8
