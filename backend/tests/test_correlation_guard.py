"""Regression guard proving correlated XRP+SOL SHORT exposure cannot bypass aggregate risk limits."""
from __future__ import annotations

from app.crypto_futures.correlation_guard import OpenExposure, evaluate_correlated_exposure


def test_blocks_correlated_xrp_sol_short_stacking():
    open_pos = [OpenExposure(symbol="XRPUSDT", direction="SHORT", risk_pct=0.60)]
    corr = {("XRPUSDT", "SOLUSDT"): 0.801}
    res = evaluate_correlated_exposure("SOLUSDT", "SHORT", 0.60, open_pos, corr, max_correlated_risk_pct=1.00)
    assert res["allowed"] is False
    assert res["projected_correlated_risk_pct"] == 1.2
    assert any("CORRELATED_DIRECTIONAL_RISK_EXCEEDED" in r for r in res["rejection_reasons"])


def test_allows_opposite_direction_or_uncorrelated():
    open_pos = [OpenExposure(symbol="XRPUSDT", direction="SHORT", risk_pct=0.60)]
    corr = {("XRPUSDT", "SOLUSDT"): 0.801}
    res_opp = evaluate_correlated_exposure("SOLUSDT", "LONG", 0.60, open_pos, corr, max_correlated_risk_pct=1.00)
    assert res_opp["allowed"] is True
    res_small = evaluate_correlated_exposure("SOLUSDT", "SHORT", 0.35, open_pos, corr, max_correlated_risk_pct=1.00)
    assert res_small["allowed"] is True
