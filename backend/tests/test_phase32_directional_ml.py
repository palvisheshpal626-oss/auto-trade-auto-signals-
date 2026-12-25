"""Deterministic Phase 32 tests: causal features, labels, governance, quantiles, and MOTI contract."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.core.directional_ml_engine import (
    DIRECTIONAL_ML_VERSION,
    FEATURE_COLUMNS_V32,
    SAFETY_LOCK,
    brier_skill_score,
    build_causal_features,
    build_prediction_contract,
    check_quantile_crossing,
    compute_future_return_labels,
    compute_prediction_uncertainty,
    enforce_label_availability,
    format_moti_ml_summary,
    govern_calibrated_probability,
    purged_chronological_splits,
)


def _synth_ohlcv(n: int = 160) -> pd.DataFrame:
    idx = np.arange(n, dtype=np.int64) * 3_600_000
    base = 100.0 + np.linspace(0.0, 20.0, n) + np.sin(np.arange(n) / 6.0) * 2.0
    return pd.DataFrame(
        {
            "open": base - 0.3,
            "high": base + 1.1,
            "low": base - 1.2,
            "close": base,
            "volume": np.full(n, 1000.0) + np.arange(n) * 3.0,
            "taker_buy_base_volume": np.full(n, 510.0),
        },
        index=idx,
    )


def test_causal_features_and_prefix_invariance():
    df = _synth_ohlcv(140)
    f1 = build_causal_features(df)
    assert list(f1.columns) == FEATURE_COLUMNS_V32

    df_mut = df.copy()
    df_mut.iloc[115:, df_mut.columns.get_loc("close")] *= 4.0
    df_mut.iloc[115:, df_mut.columns.get_loc("high")] *= 4.0
    f2 = build_causal_features(df_mut)

    # All strictly earlier bars must be bit-for-bit identical
    diff = np.nanmax(np.abs(f1.iloc[:114].to_numpy() - f2.iloc[:114].to_numpy()))
    assert diff < 1e-12


def test_labels_availability_and_purged_splits():
    df = _synth_ohlcv(260)
    ts = pd.Series(df.index, index=df.index)
    lbls = compute_future_return_labels(
        df["close"],
        horizon_bars=24,
        round_trip_cost_bps=12.0,
        neutral_buffer_bps=15.0,
        open_time_ms=ts,
    )
    assert np.allclose(
        lbls["simple_return"].dropna().iloc[0],
        (df["close"].iloc[24] - df["close"].iloc[0]) / df["close"].iloc[0],
    )
    assert np.allclose(
        lbls["log_return"].dropna().iloc[0],
        np.log(df["close"].iloc[24] / df["close"].iloc[0]),
    )
    assert set(lbls["direction_3class"].dropna().unique()).issubset({-1.0, 0.0, 1.0})
    assert lbls["economic_outcome_long"].iloc[-1] == "UNRESOLVED"

    # Label availability governance blocks future-settled outcomes
    cutoff = int(df.index[100])
    allowed = enforce_label_availability(lbls, cutoff)
    assert (allowed["outcome_available_ms"] <= cutoff).all()
    assert len(allowed) < len(lbls)

    # Purged chronological splits enforce embargo gap
    folds = purged_chronological_splits(260, n_folds=3, embargo_bars=12, min_train_frac=0.45)
    assert len(folds) == 3
    for f in folds:
        assert f["train"][1] < f["calibration"][0]
        assert f["calibration"][1] <= f["test"][0]
        assert f["test"][1] > f["test"][0]


def test_calibration_quantile_uncertainty_and_contract():
    assert check_quantile_crossing(-0.02, 0.0, 0.03) is False
    assert check_quantile_crossing(0.02, 0.0, 0.03) is True

    # Invalid / negative BSS calibration must return calibrated_probability=None
    gov_bad = govern_calibrated_probability(raw_score=0.72, calibrated_prob=0.65, bss=-0.02, sample_count=500)
    assert gov_bad["calibrated_probability"] is None
    assert gov_bad["raw_model_score"] == 0.72
    assert gov_bad["calibration_status"] == "INVALID_NEGATIVE_BSS"

    gov_small = govern_calibrated_probability(raw_score=0.72, calibrated_prob=0.65, bss=0.05, sample_count=20)
    assert gov_small["calibrated_probability"] is None

    gov_ok = govern_calibrated_probability(raw_score=0.72, calibrated_prob=0.63, bss=0.04, sample_count=400)
    assert gov_ok["calibrated_probability"] == 0.63
    assert gov_ok["calibration_status"] == "VALIDATED"

    # Brier skill score sanity
    yt = np.array([0, 1, 0, 1])
    assert brier_skill_score(yt, np.array([0.5, 0.5, 0.5, 0.5]), 0.5) == pytest.approx(0.0)

    # Uncertainty estimation
    unc = compute_prediction_uncertainty([0.60, 0.62, 0.58, 0.45])
    assert unc["status"] == "ESTIMATED"
    assert unc["agreement"] == 0.75

    pred = build_prediction_contract(
        instrument="BTCUSDT",
        prediction_horizon="24h",
        feature_timestamp="2026-12-25T12:00:00Z",
        raw_long_score=0.55,
        raw_short_score=0.45,
        expected_gross_return=0.002,
        expected_net_return=0.0008,
        return_quantiles={"q10": -0.03, "q50": 0.001, "q90": 0.04},
        long_cal_gov=gov_bad,
        short_cal_gov=gov_bad,
        uncertainty=unc,
    )
    assert pred["model_version"] == DIRECTIONAL_ML_VERSION
    assert pred["execution_allowed"] is False
    assert pred["calibrated_long_probability"] is None
    assert pred["safety_lock"]["live_trading_enabled"] is False
    assert pred["safety_lock"]["shadow_mode"] is True
    assert SAFETY_LOCK["real_trading_authorized"] is False

    msg = format_moti_ml_summary("BTCUSDT", "24h", pred)
    assert msg.startswith("Hi Vishesh!")
    assert "BTCUSDT" in msg
    assert "disabled" in msg.lower()
