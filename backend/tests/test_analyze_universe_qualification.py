"""Regression guard: /analyze-universe derives qualification dynamically and separates fresh vs stale."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.api.capital_routes import _evaluate_universe_rows


def test_dynamic_qualification_and_freshness_separation():
    now = datetime.now(UTC)
    fresh_ts = (now - timedelta(seconds=30)).isoformat()
    stale_ts = (now - timedelta(seconds=900)).isoformat()

    rows = [
        {"symbol": "SOLUSDT", "mark_price": 135.0, "analyzed_at_utc": fresh_ts, "liquidity_score": 90.0},
        {"symbol": "ETHUSDT", "mark_price": 1576.0, "analyzed_at_utc": stale_ts, "liquidity_score": 95.0},
        {"symbol": "XRPUSDT", "mark_price": 2.15, "analyzed_at_utc": fresh_ts, "liquidity_score": 85.0},
    ]
    qualified_map = {
        "SOLUSDT": {"instrument": "SOLUSDT", "direction": "LONG", "strategy_id": "SYNTH_TEST_V1"},
        "ETHUSDT": {"instrument": "ETHUSDT", "direction": "SHORT", "strategy_id": "SYNTH_STALE_V1"},
    }

    res = _evaluate_universe_rows(
        rows,
        qualified_map,
        bal=Decimal("100"),
        risk_pct_display="0.5",
        risk_pct=Decimal("0.005"),
        max_lev=5,
        max_rows=10,
        now_ts=now.timestamp(),
        currency="USDT",
    )

    assert res["universe_analyzed"] == 3
    assert res["fresh_count"] == 2
    assert res["stale_count"] == 1
    assert res["capital_feasible_count"] == 3
    assert res["fresh_capital_feasible_count"] == 2
    # Only SOLUSDT is BOTH fresh AND qualified; stale ETHUSDT MUST be rejected!
    assert res["economically_qualified_count"] == 1
    assert res["final_decision"] == "BUY"
    assert res["execution_allowed"] is False


def test_zero_qualified_returns_wait():
    now = datetime.now(UTC)
    fresh_ts = (now - timedelta(seconds=20)).isoformat()
    rows = [{"symbol": "BTCUSDT", "mark_price": 87000.0, "analyzed_at_utc": fresh_ts, "liquidity_score": 99.0}]

    res = _evaluate_universe_rows(
        rows,
        {},
        bal=Decimal("100"),
        risk_pct_display="0.5",
        risk_pct=Decimal("0.005"),
        max_lev=5,
        max_rows=10,
        now_ts=now.timestamp(),
        currency="USDT",
    )

    assert res["economically_qualified_count"] == 0
    assert res["final_decision"] == "WAIT"
    assert res["fresh_capital_feasible_count"] == 0  # 100 * 0.5% cannot satisfy BTC 100 USDT min notional
