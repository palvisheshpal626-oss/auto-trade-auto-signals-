"""Tests for M21 Self-Learning Upgrade: River, Shadow Learning, Drift, Optuna, MLflow, Governance."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from app.learning.engine import SelfLearningEngine
from app.learning.evolution import run_optuna_evolution_sync
from app.learning.models import OptimizationJobRecord, RegisterCandidatePayload
from app.learning.online_ml import LocalMLflowTracker, RiverOnlineLearner, evaluate_distribution_drift
from app.persistence.sqlite_store import SQLiteStore


def _make_paper(trades: list[dict]):
    return SimpleNamespace(
        broker=SimpleNamespace(
            trades=[SimpleNamespace(**t) for t in trades]
        )
    )


def test_river_online_learning_deduplication_and_pause(tmp_path):
    sqlite = SQLiteStore(tmp_path / "m21_river.db")
    sqlite.initialize()
    paper = _make_paper([
        {"trade_id": "t1", "strategy_id": "TF_01", "symbol": "EURUSD", "direction": "BUY", "net_pnl": 45.0, "holding_seconds": 600},
        {"trade_id": "t2", "strategy_id": "TF_01", "symbol": "EURUSD", "direction": "SELL", "net_pnl": -20.0, "holding_seconds": 400},
        {"trade_id": "t2", "strategy_id": "TF_01", "symbol": "EURUSD", "direction": "SELL", "net_pnl": -20.0, "holding_seconds": 400},  # duplicate
        {"trade_id": "t3", "strategy_id": "TF_01", "symbol": "EURUSD", "direction": "BUY", "net_pnl": 0.0, "holding_seconds": 100},  # breakeven
    ])
    eng = SelfLearningEngine(paper, sqlite)
    evs = eng.evaluate_closed_trades()
    assert len(evs) == 3
    assert eng.river_learner.samples_learned == 2  # t1 and t2 only (deduped, breakeven skipped)

    # Pause learning -> new trades must not train River
    eng.control_autonomous_ops("PAUSE_LEARNING")
    paper.broker.trades.append(
        SimpleNamespace(trade_id="t4", strategy_id="TF_01", symbol="GBPUSD", direction="BUY", net_pnl=30.0, holding_seconds=500)
    )
    eng.evaluate_closed_trades()
    assert eng.river_learner.samples_learned == 2


def test_shadow_opportunity_isolation_and_evaluation(tmp_path):
    sqlite = SQLiteStore(tmp_path / "m21_shadow.db")
    sqlite.initialize()
    eng = SelfLearningEngine(_make_paper([]), sqlite)

    t0 = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    rec = eng.shadow_tracker.record_rejected_candidate(
        candidate_id="cid-1",
        symbol="EURUSD",
        timeframe="M15",
        strategy_id="SHD_STRAT",
        direction="BUY",
        entry_price=1.1000,
        hypothetical_sl=1.0950,
        hypothetical_tp=1.1100,
        rejection_stage="ABSTAIN",
        rejection_reason="UNCALIBRATED",
        signal_timestamp_utc=t0.isoformat(),
    )
    assert rec is not None and rec.is_shadow is True

    # Subsequent candles hit TP (1.1100) without hitting SL (1.0950)
    fake_chart_ta = SimpleNamespace(
        get_candles=lambda sym, tf, count=80: [
            SimpleNamespace(timestamp=t0 - timedelta(minutes=15), high=1.1010, low=1.0900, close=1.1000),  # before signal (must ignore!)
            SimpleNamespace(timestamp=t0 + timedelta(minutes=15), high=1.1120, low=1.0980, close=1.1110),
        ]
    )
    updated = eng.shadow_tracker.evaluate_pending_with_candles(fake_chart_ta)
    assert updated == 1
    recs = eng.shadow_tracker.list_records()
    assert recs[0].hypothetical_outcome == "WIN"
    assert recs[0].hypothetical_net_r > 1.5

    # StrategyIntelligenceProfile must keep actual_trades=0 and win_rate_pct=None (N/A)
    profiles = {p["strategy_id"]: p for p in eng.get_strategy_profiles()}
    assert profiles["SHD_STRAT"]["actual_trades"] == 0
    assert profiles["SHD_STRAT"]["win_rate_pct"] is None
    assert profiles["SHD_STRAT"]["shadow_observations"] == 1
    assert profiles["SHD_STRAT"]["shadow_win_rate_pct"] == 100.0
    assert profiles["SHD_STRAT"]["status"] == "SHADOW_ONLY"


def test_drift_detection_and_champion_rollback(tmp_path):
    sqlite = SQLiteStore(tmp_path / "m21_drift.db")
    sqlite.initialize()
    eng = SelfLearningEngine(_make_paper([]), sqlite)

    base = [50.0, 45.0, 60.0, 55.0, 40.0, 52.0, 48.0, 51.0, 49.0, 53.0]
    recent = [-60.0, -55.0, -70.0, -45.0, -50.0, -65.0, -40.0, -58.0, -62.0, -52.0]
    drift_res = evaluate_distribution_drift(base, recent)
    assert drift_res["drift_detected"] is True
    assert drift_res["psi"] >= 0.25

    rep = eng.check_drift(pnls_override=base + recent)
    assert rep.drift_detected is True

    # Register + promote + rollback
    c1 = eng.register_challenger(RegisterCandidatePayload(model_name="Baseline", version="1.0"))
    eng.promote_challenger(c1.model_id, confirm=True, reason="Initial")
    c2 = eng.register_challenger(RegisterCandidatePayload(model_name="Challenger", version="2.0", oos_expectancy=0.4))
    eng.promote_challenger(c2.model_id, confirm=True, reason="Upgrade")
    rb = eng.rollback_champion(confirm=True, reason="Drift")
    assert rb.to_model_id == c1.model_id


def test_optuna_evolution_and_mlflow_tracking(tmp_path):
    sqlite = SQLiteStore(tmp_path / "m21_opt.db")
    sqlite.initialize()
    eng = SelfLearningEngine(_make_paper([]), sqlite)
    mlf = LocalMLflowTracker(tracking_dir=tmp_path / "mlflow")

    # Synthetic trending + oscillating candles (200 bars)
    rng = np.random.default_rng(7)
    prices = 1.1000 + np.cumsum(rng.normal(0.0002, 0.0012, size=200))
    candles = [
        SimpleNamespace(
            open=float(p),
            high=float(p + 0.0015),
            low=float(p - 0.0012),
            close=float(p + 0.0003),
        )
        for p in prices
    ]
    job = OptimizationJobRecord(job_id="opt_test_1", strategy_id="TF_01", symbol="EURUSD", timeframe="M15", total_trials=5)
    out = run_optuna_evolution_sync(candles=candles, job=job, mlflow_tracker=mlf, learning_engine=eng)
    assert out.status == "COMPLETED"
    assert out.current_trial == 5
    assert out.mlflow_status == "RECORDED"
    assert out.mlflow_run_id is not None
    assert "ema_fast" in out.best_params
    if out.sample_trades < 15:
        assert out.rejection_reason is not None and "INSUFFICIENT_EVIDENCE" in out.rejection_reason


def test_river_reconciliation_and_baselines(tmp_path):
    sqlite = SQLiteStore(tmp_path / "m21_recon.db")
    sqlite.initialize()
    paper = _make_paper([
        {"trade_id": "r1", "strategy_id": "TF_01", "symbol": "EURUSD", "direction": "BUY", "net_pnl": 20.0, "holding_seconds": 300},
        {"trade_id": "r2", "strategy_id": "TF_01", "symbol": "EURUSD", "direction": "SELL", "net_pnl": -15.0, "holding_seconds": 300},
        {"trade_id": "r3", "strategy_id": "TF_01", "symbol": "EURUSD", "direction": "BUY", "net_pnl": 0.0, "holding_seconds": 120},
    ])
    eng = SelfLearningEngine(paper, sqlite)
    eng.evaluate_closed_trades()
    rec = eng.get_river_reconciliation()
    assert rec["verified_training_trades"] == 3
    assert rec["metrics"]["samples_learned"] == 2
    assert rec["metrics"]["skipped_breakeven"] == 1
    assert rec["metrics"]["majority_baseline_accuracy"] == 0.5
    assert rec["metrics"]["constant_baseline_log_loss"] is not None


def test_evidently_sidecar_drift_and_insufficient_samples():
    from app.learning.online_ml import evaluate_evidently_drift

    # Insufficient data
    insuff = evaluate_evidently_drift([{"f1": 1.0}], [{"f1": 2.0}])
    assert insuff["status"] == "INSUFFICIENT_DATA"
    assert insuff["drift_detected"] is False

    # Genuine drift across reference vs current market/prediction datasets
    ref = [{"f1": float(i), "pred": 0.65 + (i % 3) * 0.02, "spread": 10.0} for i in range(12)]
    cur = [{"f1": float(i + 50), "pred": 0.20 + (i % 3) * 0.02, "spread": 45.0} for i in range(12)]
    res = evaluate_evidently_drift(ref, cur)
    assert res["library"] == "evidently"
    assert res["version"] == "0.7.23"
    assert res["drift_detected"] is True
    assert res["drifted_columns"] >= 1
    assert res["data_quality"]["reference_rows"] == 12
    assert res["data_quality"]["current_rows"] == 12


def test_entry_snapshot_and_loss_mistake_categorization(tmp_path):
    sqlite = SQLiteStore(tmp_path / "m21_loss.db")
    sqlite.initialize()
    paper = _make_paper([
        {"trade_id": "loss_1", "strategy_id": "TF_01", "symbol": "EURUSD", "direction": "BUY", "net_pnl": -55.0, "holding_seconds": 120},
        {"trade_id": "loss_2", "strategy_id": "TF_01", "symbol": "EURUSD", "direction": "BUY", "net_pnl": -40.0, "holding_seconds": 90},
    ])
    eng = SelfLearningEngine(paper, sqlite)
    eng.capture_entry_snapshot(
        position_ticket=9001,
        symbol="EURUSD",
        strategy_id="TF_01",
        snapshot={"regime": "SIDEWAYS", "spread_points": 12.0, "risk_reward": 2.0},
    )
    eng.evaluate_closed_trades()
    summary = eng.get_loss_lessons_summary()
    assert summary["total_losses_analyzed"] == 2
    assert summary["avoidable_count"] == 2
    assert summary["category_counts"].get("WRONG_MARKET_REGIME") == 2
    assert summary["recurring_mistakes"][0]["category"] == "WRONG_MARKET_REGIME"
