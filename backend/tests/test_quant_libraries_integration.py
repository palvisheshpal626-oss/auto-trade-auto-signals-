"""Phase 16: Quantitative Library Integration & Parity Tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from app.quant_research.ablation_tournament import adwin_change_detected
from app.quant_research.data_foundation import PointInTimeFeatureEngine
from app.quant_research.library_adapters import (
    IndicatorParityAdapter,
    LibraryHealthRegistry,
    QuantStatsAnalyticsAdapter,
    VectorBTResearchAdapter,
)
from app.quant_research.meta_labeling import MetaLabelingEngine, build_triple_barrier_labels
from app.quant_research.regime_classifier import MarketRegimeEngine


def _make_bars(n: int = 240, seed: int = 99) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start = datetime(2026, 2, 2, 8, 0, tzinfo=UTC)
    closes = [1.1000]
    for i in range(1, n):
        closes.append(max(0.5, closes[-1] * (1.0 + 0.0012 * np.sin(i / 15.0) + rng.normal(0.0, 0.0007))))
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
                "tick_volume": int(100 + rng.integers(0, 120)),
                "spread": 0.00015,
            }
        )
    return pd.DataFrame(rows)


def test_library_health_manifest_reports_real_versions() -> None:
    manifest = LibraryHealthRegistry().build_manifest()
    by_name = {x["name"]: x for x in manifest["libraries"]}
    for pkg in ("TA-Lib", "pandas-ta-classic", "scikit-learn", "hmmlearn", "optuna", "river", "quantstats"):
        assert by_name[pkg]["installed"] is True
        assert by_name[pkg]["import_status"] == "OK"
        assert by_name[pkg]["integration_status"] == "INTEGRATED"
    assert by_name["vectorbt"]["integration_status"] == "RESEARCH_ONLY"
    assert by_name["pyqlib"]["integration_status"] == "COMPATIBILITY_BLOCKED"
    assert by_name["lean-cli"]["integration_status"] == "COMPATIBILITY_BLOCKED"


def test_talib_and_pandas_ta_indicator_parity() -> None:
    df = _make_bars(200)
    res = IndicatorParityAdapter().evaluate_parity(df)
    assert res["status"] == "PASSED"
    assert len(res["checks"]) >= 4
    assert all(c["parity_ok"] for c in res["checks"])
    assert "ema_21_last" in res["talib_snapshot"]
    assert "pandas_ta_rsi_last" in res["pandas_ta_snapshot"]


def test_hmmlearn_regime_challenger_runs() -> None:
    df = _make_bars(200)
    feats = PointInTimeFeatureEngine().build_features(df)
    res = MarketRegimeEngine().evaluate_with_challenger("EURUSD", "M15", feats)
    assert any("hmm=" in n or "hmmlearn" in n for n in res.notes)


def test_sklearn_multi_model_selection() -> None:
    df = _make_bars(320)
    feats = PointInTimeFeatureEngine().build_features(df)
    c = df["close"]
    sigs = pd.Series("WAIT", index=df.index)
    sigs[c.ewm(span=9, adjust=False).mean() > c.ewm(span=21, adjust=False).mean()] = "BUY"
    sigs[c.ewm(span=9, adjust=False).mean() < c.ewm(span=21, adjust=False).mean()] = "SELL"
    labeled = build_triple_barrier_labels(df, sigs, tp_atr_mult=1.5, sl_atr_mult=1.0, horizon_bars=12)
    eng = MetaLabelingEngine()
    chosen = eng.select_best_model_family(feats, labeled)
    assert chosen in ("logistic", "rf", "et", "hgb")


def test_river_adwin_quantstats_and_vectorbt() -> None:
    # River ADWIN + z-test
    shifted = [1.0] * 25 + [-4.0] * 25
    detected, _ = adwin_change_detected(shifted)
    assert detected is True

    # QuantStats
    rets = pd.Series([0.01, -0.005, 0.015, 0.008, -0.004, 0.012])
    qs_res = QuantStatsAnalyticsAdapter().analyze_returns(rets, "MT5_DEMO")
    assert qs_res["status"] == "READY"
    assert isinstance(qs_res["sharpe"], float)

    # VectorBT
    df = _make_bars(200)
    vbt_res = VectorBTResearchAdapter().run_ema_crossover_research(df)
    assert vbt_res["tag"] == "VECTORBT_RESEARCH"
    assert vbt_res["status"] == "COMPLETED"
