"""Phase 47: Causal Alpha Discovery, Feature Quality Firewall & IC tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from app.core.phase47_alpha_engine import (
    SAFETY_LOCK,
    calc_order_book_imbalance,
    calc_relative_return,
    calc_relative_volume_causal,
    calc_simple_return,
    calc_volume_delta,
    compute_rank_ic,
    find_redundant_pairs,
    format_moti_phase47_summary,
    funding_if_available,
    pivot_if_confirmed,
    validate_feature_matrix,
)


def test_phase47_safety_lock_immutable() -> None:
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["adapter_capability"] == "DATA_ONLY"
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["execution_allowed"] is False


def test_section110_fixture_a_simple_return() -> None:
    assert abs(calc_simple_return(100.0, 105.0) - 0.05) < 1e-12


def test_section110_fixture_b_relative_volume_excludes_current() -> None:
    rvol = calc_relative_volume_causal(300.0, np.array([100.0, 100.0, 100.0]))
    assert rvol == 3.0


def test_section110_fixture_c_order_book_imbalance() -> None:
    assert abs((calc_order_book_imbalance(600.0, 400.0) or 0.0) - 0.20) < 1e-12


def test_section110_fixture_d_volume_delta() -> None:
    assert calc_volume_delta(700.0, 300.0) == 400.0


def test_section110_fixture_e_relative_return_vs_btc() -> None:
    assert abs(calc_relative_return(0.04, 0.02) - 0.02) < 1e-12


def test_section110_fixture_f_future_funding_unavailable() -> None:
    assert funding_if_available(0.0001, published_ts_ms=2000, decision_ts_ms=1000) is None
    assert funding_if_available(0.0001, published_ts_ms=1000, decision_ts_ms=1000) == 0.0001


def test_section110_fixture_g_delayed_pivot_confirmation() -> None:
    assert pivot_if_confirmed(105.0, pivot_bar_idx=10, confirm_bars=3, current_bar_idx=12) is None
    assert pivot_if_confirmed(105.0, pivot_bar_idx=10, confirm_bars=3, current_bar_idx=13) == 105.0


def test_section110_fixture_h_leakage_detected() -> None:
    df = pd.DataFrame({
        "ret_1": np.linspace(-0.02, 0.02, 10),
        "fwd_ret_24h": np.linspace(-0.05, 0.05, 10),
    })
    res = validate_feature_matrix(df, ["ret_1", "fwd_ret_24h"])
    assert res["status"] == "LEAKAGE_DETECTED"
    assert "fwd_ret_24h" in res["leaking_features"]
    assert "ret_1" in res["valid_features"]


def test_rank_ic_and_redundancy_and_moti() -> None:
    x = np.linspace(0, 10, 100)
    y = x * 2.0 + 1.0
    ic = compute_rank_ic(x, y)
    assert ic == 1.0

    df = pd.DataFrame({"a": x, "b": y, "c": np.sin(x)})
    pairs = find_redundant_pairs(df, ["a", "b", "c"], threshold=0.85)
    assert len(pairs) == 1
    assert pairs[0]["feature_a"] == "a" and pairs[0]["feature_b"] == "b"

    msg = format_moti_phase47_summary({
        "valid_feature_count": 16,
        "top_factor_name": "zscore_24",
        "top_factor_ic_24h": -0.04,
        "redundant_pair_count": 2,
    })
    assert msg.startswith("Hi Vishesh!")
    assert "live trading remains disabled" in msg.lower()


def test_all_64_phase47_reports_exist() -> None:
    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    reports = list(docs_dir.glob("PHASE_47_*.md"))
    assert len(reports) >= 64, f"Expected >= 64 Phase 47 reports, found {len(reports)}"
    for fp in reports:
        assert fp.stat().st_size > 100, f"Report too small: {fp.name}"
