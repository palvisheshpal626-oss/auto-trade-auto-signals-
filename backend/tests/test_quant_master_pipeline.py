"""Phase 15 & 16 Release Gate Tests for Quant Intelligence Master Upgrade."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from app.persistence.sqlite_store import SQLiteStore
from app.quant_research.ablation_tournament import (
    adwin_change_detected,
    purged_embargoed_splits,
    run_entry_filter_ablation,
)
from app.quant_research.data_foundation import PointInTimeFeatureEngine, QuantDataFoundation
from app.quant_research.meta_labeling import MetaLabelingEngine, build_triple_barrier_labels
from app.quant_research.regime_classifier import MarketRegimeEngine, MarketRegimeLabel


def _make_ohlc(n: int = 320, seed: int = 42, drift: float = 0.0002) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
    closes = [1.1000]
    for i in range(1, n):
        # Alternating trend & mean reversion waves for realistic signal generation
        wave = drift * np.sin(i / 18.0) + rng.normal(0.0, 0.0008)
        closes.append(max(0.5, closes[-1] * (1.0 + wave)))
    rows = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i > 0 else c
        h = max(o, c) + abs(rng.normal(0.0003, 0.00015))
        l = min(o, c) - abs(rng.normal(0.0003, 0.00015))
        rows.append(
            {
                "timestamp_utc": (start + timedelta(minutes=15 * i)).isoformat(),
                "open": round(o, 5),
                "high": round(h, 5),
                "low": round(l, 5),
                "close": round(c, 5),
                "tick_volume": int(100 + rng.integers(0, 80)),
                "spread": 0.00015,
            }
        )
    return pd.DataFrame(rows)


def test_sqlite_dedupes_execution_trades_by_position_ticket(tmp_path) -> None:
    db_path = tmp_path / "test_dedup.db"
    store = SQLiteStore(db_path)
    store.initialize()
    base = {
        "trade_id": "mtrd_1",
        "position_ticket": 59861740623,
        "symbol": "EURUSD",
        "direction": "BUY",
        "strategy_id": "TF_01",
        "realized_pnl": -4.92,
        "closed_at_utc": "2026-12-17T05:08:35+00:00",
    }
    dup = {**base, "trade_id": "mtrd_2", "closed_at_utc": "2026-12-17T05:08:37+00:00"}
    store.upsert_execution_trade(base)
    store.upsert_execution_trade(dup)
    trades = store.list_execution_trades(limit=50)
    assert len(trades) == 1
    assert trades[0]["position_ticket"] == 59861740623


def test_data_quality_gate_and_pit_leakage_test() -> None:
    df = _make_ohlc(200)
    dq = QuantDataFoundation()
    rep = dq.validate_bars(df, symbol="EURUSD", timeframe="M15")
    assert rep.is_valid is True
    assert rep.duplicate_timestamps == 0
    assert rep.invalid_ohlc_bars == 0

    # Break dataset with duplicate timestamp & invalid OHLC -> must fail gate
    bad = pd.concat([df.iloc[:10], df.iloc[9:10], df.iloc[10:]], ignore_index=True)
    bad.loc[5, "high"] = bad.loc[5, "low"] - 0.001
    bad_rep = dq.validate_bars(bad, symbol="EURUSD", timeframe="M15")
    assert bad_rep.is_valid is False
    assert bad_rep.duplicate_timestamps >= 1
    assert bad_rep.invalid_ohlc_bars >= 1

    fe = PointInTimeFeatureEngine()
    assert fe.verify_no_feature_leakage(df, t_index=100) is True


def test_regime_classifier_and_gmm_challenger() -> None:
    df = _make_ohlc(220, drift=0.0012)
    feats = PointInTimeFeatureEngine().build_features(df)
    res = MarketRegimeEngine().evaluate_with_challenger("EURUSD", "M15", feats)
    assert isinstance(res.regime, MarketRegimeLabel)
    assert 0.0 <= res.confidence <= 1.0
    assert 0.0 <= res.state_stability <= 1.0


def test_meta_labeling_calibration_and_abstain() -> None:
    df = _make_ohlc(420, seed=7, drift=0.0015)
    feats = PointInTimeFeatureEngine().build_features(df)
    c = df["close"]
    ema9 = c.ewm(span=9, adjust=False).mean()
    ema21 = c.ewm(span=21, adjust=False).mean()
    signals = pd.Series("WAIT", index=df.index)
    signals[ema9 > ema21] = "BUY"
    signals[ema9 < ema21] = "SELL"

    labeled = build_triple_barrier_labels(df, signals, tp_atr_mult=1.5, sl_atr_mult=1.0, horizon_bars=12)
    assert len(labeled) >= 40
    eng = MetaLabelingEngine(model_family="logistic")
    cal_reports = eng.fit_and_calibrate(feats, labeled)
    assert "uncalibrated" in cal_reports
    assert "sigmoid" in cal_reports
    assert "isotonic" in cal_reports
    assert 0.0 <= eng.oos_ece <= 1.0

    # WAIT primary signal must always ABSTAIN
    wait_pred = eng.predict_signal("TF_01", "WAIT", feats.iloc[-1])
    assert wait_pred.decision == "ABSTAIN"

    # Untrained engine must ABSTAIN with INSUFFICIENT_DATA
    untrained = MetaLabelingEngine()
    un_pred = untrained.predict_signal("TF_01", "BUY", feats.iloc[-1])
    assert un_pred.decision == "ABSTAIN"
    assert un_pred.calibration_status == "INSUFFICIENT_DATA"
    assert un_pred.calibrated_probability is None
    assert "INSUFFICIENT DATA" in un_pred.reason

    # Uncalibrated model must NEVER expose calibrated_probability
    eng.calibration_status = "UNCALIBRATED"
    eng.calibration_method = "uncalibrated"
    eng.calibrated_model = None
    uncal_pred = eng.predict_signal("TF_01", "BUY", feats.iloc[-1])
    assert uncal_pred.calibration_status == "UNCALIBRATED"
    assert uncal_pred.calibrated_probability is None
    assert uncal_pred.decision == "ABSTAIN"

    # Training audit & 4-model comparison check
    eng.select_best_model_family(feats, labeled)
    eng.fit_and_calibrate(feats, labeled)
    assert len(eng.model_comparison) == 4
    assert eng.training_audit["labeled_examples"] == len(labeled)
    assert eng.training_audit["feature_count"] == len(feats.columns)


def test_purged_cv_holdout_ablation_and_adwin() -> None:
    splits, holdout = purged_embargoed_splits(n_samples=300, n_splits=4, label_horizon=16, embargo_bars=8, holdout_pct=0.20)
    assert holdout == (240, 300)
    assert len(splits) >= 3
    for sp in splits:
        assert sp.train_indices.max() <= sp.test_indices.min() - 16
        assert sp.test_indices.max() < holdout[0]

    df = _make_ohlc(320, seed=11, drift=0.001)
    feats = PointInTimeFeatureEngine().build_features(df)
    c = df["close"]
    sigs = pd.Series("WAIT", index=df.index)
    sigs[c.ewm(span=9, adjust=False).mean() > c.ewm(span=21, adjust=False).mean()] = "BUY"
    sigs[c.ewm(span=9, adjust=False).mean() < c.ewm(span=21, adjust=False).mean()] = "SELL"
    ablation = run_entry_filter_ablation(df, feats, sigs)
    assert len(ablation) == 5
    assert ablation[0].filter_name == "BASELINE"

    stationary = [1.0, 0.9, 1.1, 1.0, 0.95, 1.05] * 4
    shifted = [1.0] * 15 + [-3.0] * 15
    assert adwin_change_detected(stationary)[0] is False
    assert adwin_change_detected(shifted)[0] is True
