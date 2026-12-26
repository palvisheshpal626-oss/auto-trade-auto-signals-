"""Regression guard proving signed correlation & atomic reservations prevent aggregate risk bypass."""
from __future__ import annotations

import threading

from app.crypto_futures.correlation_guard import (
    AtomicPortfolioRiskGuard,
    OpenExposure,
    compute_rolling_pairwise_corr,
    evaluate_correlated_exposure,
)


def test_blocks_correlated_xrp_sol_short_stacking():
    open_pos = [OpenExposure(symbol="XRPUSDT", direction="SHORT", risk_pct=0.60)]
    corr = {("XRPUSDT", "SOLUSDT"): 0.801}
    res = evaluate_correlated_exposure("SOLUSDT", "SHORT", 0.60, open_pos, corr, max_correlated_risk_pct=1.00)
    assert res["allowed"] is False
    assert res["projected_correlated_risk_pct"] == 1.2
    assert res["correlation_data_complete"] is True
    assert any("CORRELATED_DIRECTIONAL_RISK_EXCEEDED" in r for r in res["rejection_reasons"])


def test_allows_opposite_direction_positive_corr_and_uncorrelated():
    open_pos = [OpenExposure(symbol="XRPUSDT", direction="SHORT", risk_pct=0.60)]
    corr = {("XRPUSDT", "SOLUSDT"): 0.801}
    res_opp = evaluate_correlated_exposure("SOLUSDT", "LONG", 0.60, open_pos, corr, max_correlated_risk_pct=1.00)
    assert res_opp["allowed"] is True
    res_small = evaluate_correlated_exposure("SOLUSDT", "SHORT", 0.35, open_pos, corr, max_correlated_risk_pct=1.00)
    assert res_small["allowed"] is True


def test_blocks_opposite_direction_when_asset_corr_is_negative():
    # LONG A + SHORT B with asset_corr = -0.80 => signed_corr = (+1)*(-1)*(-0.80) = +0.80 (STACKED RISK!)
    open_pos = [OpenExposure(symbol="AAAUSDT", direction="LONG", risk_pct=0.60)]
    corr = {("AAAUSDT", "BBBUSDT"): -0.80}
    res = evaluate_correlated_exposure("BBBUSDT", "SHORT", 0.60, open_pos, corr, max_correlated_risk_pct=1.00)
    assert res["allowed"] is False
    assert res["correlated_with"][0]["signed_corr"] == 0.8


def test_missing_corr_is_reported_explicitly():
    open_pos = [OpenExposure(symbol="ETHUSDT", direction="LONG", risk_pct=0.50)]
    res = evaluate_correlated_exposure("NEWUSDT", "LONG", 0.50, open_pos, {})
    assert res["allowed"] is True
    assert res["correlation_data_complete"] is False
    assert res["missing_corr_pairs"] == ["NEWUSDT:ETHUSDT"]


def test_atomic_guard_blocks_concurrent_correlated_race():
    guard = AtomicPortfolioRiskGuard(default_ttl_seconds=60.0)
    corr = {("XRPUSDT", "SOLUSDT"): 0.801}
    results: list[dict] = []
    lock = threading.Lock()

    def worker(rid: str, sym: str):
        r = guard.try_reserve(rid, sym, "SHORT", 0.60, [], corr, max_correlated_risk_pct=1.00)
        with lock:
            results.append(r)

    t1 = threading.Thread(target=worker, args=("r1", "XRPUSDT"))
    t2 = threading.Thread(target=worker, args=("r2", "SOLUSDT"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    allowed = sum(1 for r in results if r["allowed"])
    blocked = sum(1 for r in results if not r["allowed"])
    assert allowed == 1
    assert blocked == 1
    assert guard.release("r1") or guard.release("r2")


def test_rolling_pairwise_corr():
    a = [0.01 * ((i % 7) - 3) for i in range(100)]
    b = [0.02 * ((i % 7) - 3) for i in range(100)]
    rc = compute_rolling_pairwise_corr(a, b, windows=(50, 120))
    assert rc["w50"] == 1.0
    assert rc["w120"] is None
