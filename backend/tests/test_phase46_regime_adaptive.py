"""Phase 46: Multi-Dimensional Market Regime & Adaptive Strategy Selection tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from app.core.phase46_regime_adaptive import (
    SAFETY_LOCK,
    RegimeHysteresis,
    classify_multidim_regime,
    format_moti_phase46_summary,
    has_sufficient_independent_evidence,
    profile_instrument_returns,
    select_adaptive_strategy,
)


def test_phase46_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_multidim_regime_classification() -> None:
    r = classify_multidim_regime(ema_spread=0.02, efficiency_ratio=0.45, vol_percentile=0.80, spread_bps=2.0, shock_zscore=0.5)
    assert r["directional"] == "STRONG_BULLISH_TREND"
    assert r["volatility"] == "HIGH_VOLATILITY"
    assert r["liquidity"] == "HEALTHY_LIQUIDITY"
    assert r["event"] == "NORMAL_MARKET"

    shock = classify_multidim_regime(ema_spread=-0.02, efficiency_ratio=0.40, vol_percentile=0.98, spread_bps=25.0, shock_zscore=5.0)
    assert shock["directional"] == "STRONG_BEARISH_TREND"
    assert shock["volatility"] == "EXTREME_VOLATILITY"
    assert shock["liquidity"] == "LIQUIDITY_STRESS"
    assert shock["event"] == "MARKET_SHOCK"


def test_regime_hysteresis_and_emergency_override() -> None:
    h = RegimeHysteresis(min_confirm_bars=3, current_state="RANGE_BOUND")
    assert h.update("WEAK_BULLISH_TREND") == "RANGE_BOUND"
    assert h.update("WEAK_BULLISH_TREND") == "RANGE_BOUND"
    assert h.update("WEAK_BULLISH_TREND") == "WEAK_BULLISH_TREND"
    # Emergency override must bypass min_confirm_bars immediately
    assert h.update("MARKET_SHOCK", is_emergency=True) == "MARKET_SHOCK"


def test_instrument_profiler_and_small_sample_protection() -> None:
    closes = np.linspace(100.0, 120.0, 100)
    p = profile_instrument_returns(closes)
    assert p["status"] == "PROFILED"
    assert p["bars"] == 100
    assert p["efficiency_ratio"] > 0.99

    assert has_sufficient_independent_evidence(10, min_n=30) is False
    assert has_sufficient_independent_evidence(30, min_n=30) is True


def test_adaptive_strategy_selector_waits_when_unvalidated() -> None:
    res = select_adaptive_strategy([
        {"strategy_id": "s1", "validated": False, "independent_n": 100, "expected_net_r": 0.5},
        {"strategy_id": "s2", "validated": True, "independent_n": 10, "expected_net_r": 0.8},
    ])
    assert res["decision"] == "WAIT"
    assert res["selected_strategy_id"] is None

    ok = select_adaptive_strategy([
        {"strategy_id": "s3", "validated": True, "independent_n": 50, "expected_net_r": 0.25},
        {"strategy_id": "s4", "validated": True, "independent_n": 50, "expected_net_r": 0.40},
    ])
    assert ok["decision"] == "SELECTED_SHADOW_ONLY"
    assert ok["selected_strategy_id"] == "s4"


def test_moti_summary_and_all_55_reports() -> None:
    msg = format_moti_phase46_summary({
        "profiled_instruments": 10,
        "best_combo_label": "D1_7d:MEAN_REV_SHORT",
        "best_combo_net_bps": 12.0,
        "validated_count": 0,
    })
    assert msg.startswith("Hi Vishesh!")
    assert "10" in msg
    assert "live trading remains disabled" in msg.lower()

    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_46_*.md"))
    assert len(reports) >= 55, f"Expected >= 55 Phase 46 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"
