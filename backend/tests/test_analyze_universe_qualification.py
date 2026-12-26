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


def test_dynamic_cost_rejects_wide_spread_below_1_80_net_rr():
    now = datetime.now(UTC)
    fresh_ts = (now - timedelta(seconds=15)).isoformat()
    rows = [
        {
            "symbol": "ILLIQUSDT",
            "mark_price": 10.0,
            "analyzed_at_utc": fresh_ts,
            "liquidity_score": 40.0,
            "spread_bps": 60.0,  # huge spread pushes net R:R well below 1.80
            "funding_rate_bps": 5.0,
        }
    ]
    qualified_map = {"ILLIQUSDT": {"instrument": "ILLIQUSDT", "direction": "LONG", "strategy_id": "SYNTH_WIDE_V1"}}
    res = _evaluate_universe_rows(
        rows,
        qualified_map,
        bal=Decimal("1000"),
        risk_pct_display="0.5",
        risk_pct=Decimal("0.005"),
        max_lev=5,
        max_rows=10,
        now_ts=now.timestamp(),
        currency="USDT",
    )
    assert res["cost_model"] == "DYNAMIC_TRADE_COST_ENGINE_V1"
    assert res["net_rr_rejected_count"] == 1
    assert res["economically_qualified_count"] == 0
    assert res["final_decision"] == "WAIT"


def test_correlation_guard_blocks_stacked_qualified_signal():
    from app.crypto_futures.correlation_guard import OpenExposure

    now = datetime.now(UTC)
    fresh_ts = (now - timedelta(seconds=15)).isoformat()
    rows = [
        {
            "symbol": "SOLUSDT",
            "mark_price": 135.0,
            "analyzed_at_utc": fresh_ts,
            "liquidity_score": 90.0,
            "spread_bps": 1.0,
            "funding_rate_bps": 1.0,
        }
    ]
    qualified_map = {"SOLUSDT": {"instrument": "SOLUSDT", "direction": "SHORT", "strategy_id": "SYNTH_SOL_SHORT"}}
    res = _evaluate_universe_rows(
        rows,
        qualified_map,
        bal=Decimal("1000"),
        risk_pct_display="0.6",
        risk_pct=Decimal("0.006"),
        max_lev=5,
        max_rows=10,
        now_ts=now.timestamp(),
        currency="USDT",
        open_exposures=[OpenExposure(symbol="XRPUSDT", direction="SHORT", risk_pct=0.6)],
        corr_matrix={("XRPUSDT", "SOLUSDT"): 0.801},
    )
    assert res["correlation_guard"] == "SIGNED_EXPOSURE_GUARD_V2"
    assert res["correlation_blocked_count"] == 1
    assert res["economically_qualified_count"] == 0
    assert res["final_decision"] == "WAIT"
