"""Phase 13 deterministic unit tests — portfolio, correlation & risk intelligence."""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.crypto_futures.portfolio_intelligence import (
    AtomicRiskReservationLedger,
    calculate_safe_position_size,
    compute_aligned_log_returns,
    compute_btc_beta,
    compute_correlation_and_covariance,
    compute_portfolio_variance_and_risk,
    compute_var_and_expected_shortfall,
    run_portfolio_stress_scenarios,
)


def test_phase13_returns_corr_cov_psd_and_beta():
    rng = np.random.default_rng(42)
    idx = pd.date_range("2026-01-01", periods=120, freq="h")
    btc = 100.0 * np.cumprod(1.0 + rng.normal(0.0, 0.01, size=120))
    eth = 100.0 * np.cumprod(1.0 + 0.8 * (np.diff(btc, prepend=btc[0]) / btc) + rng.normal(0.0, 0.005, size=120))
    sol = 100.0 * np.cumprod(1.0 + 1.2 * (np.diff(btc, prepend=btc[0]) / btc) + rng.normal(0.0, 0.01, size=120))
    rets = compute_aligned_log_returns({
        "BTCUSDT": pd.Series(btc, index=idx),
        "ETHUSDT": pd.Series(eth, index=idx),
        "SOLUSDT": pd.Series(sol, index=idx),
    })
    assert len(rets) == 119
    cc = compute_correlation_and_covariance(rets)
    assert cc["status"] == "OK"
    assert cc["covariance_is_psd"] is True
    assert cc["pearson"]["BTCUSDT"]["ETHUSDT"] > 0.5
    beta = compute_btc_beta(rets["ETHUSDT"].to_numpy(), rets["BTCUSDT"].to_numpy())
    assert beta["status"] == "OK" and 0.4 < beta["beta"] < 1.2


def test_phase13_variance_var_es_and_stress():
    cov = np.array([[0.0004, 0.0002], [0.0002, 0.0009]])
    w = np.array([0.5, 0.5])
    pr = compute_portfolio_variance_and_risk(w, cov)
    assert pr["status"] == "OK" and pr["diversification_ratio"] > 1.0
    assert 0.49 < pr["hhi_concentration"] < 0.51

    rng = np.random.default_rng(7)
    ve = compute_var_and_expected_shortfall(rng.normal(0.0, 0.02, size=200), alpha=0.95)
    assert ve["status"] == "OK" and ve["expected_shortfall_pct"] >= ve["var_loss_pct"]

    st = run_portfolio_stress_scenarios([{"direction": "LONG", "notional": 1000.0, "btc_beta": 1.2}], shocks_pct=(-10.0,))
    assert abs(st[0]["estimated_pnl"] - (-120.0)) < 1e-6 and st[0]["is_forecast"] is False


def test_phase13_safe_sizing_never_exceeds_budget():
    sz = calculate_safe_position_size(equity=10_000.0, risk_pct=0.01, entry_price=50_000.0, stop_price=49_000.0, qty_step=0.001, fee_bps_round_trip=15.0)
    assert sz["valid"] is True and sz["within_budget"] is True
    assert sz["post_rounding_risk"] <= 100.0
    assert sz["execution_allowed"] is False

    bad = calculate_safe_position_size(equity=100.0, risk_pct=0.01, entry_price=50_000.0, stop_price=49_000.0, qty_step=0.001, min_notional=5.0)
    assert bad["valid"] is False


def test_phase13_atomic_risk_reservation_ledger():
    led = AtomicRiskReservationLedger(max_total_risk=200.0)
    assert led.reserve("c1", 120.0)["accepted"] is True
    assert led.reserve("c1", 10.0)["accepted"] is False  # dup
    assert led.reserve("c2", 100.0)["accepted"] is False  # over budget
    assert led.reserve("c3", 80.0)["accepted"] is True
    assert led.release("c1") is True
    assert led.reserve("c2", 100.0)["accepted"] is True
