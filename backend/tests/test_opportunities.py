"""Unit tests for the Global Best Trade Opportunity Engine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.opportunities.engine import GlobalOpportunityEngine
from app.opportunities.models import SignalClassification, SignalLifecycleState


class _FakeCandle:
    def __init__(self, close: float, high: float | None = None, low: float | None = None) -> None:
        self.close = close
        self.high = high if high is not None else close + 0.0005
        self.low = low if low is not None else close - 0.0005


@pytest.mark.asyncio
async def test_no_trade_when_all_candidates_rejected() -> None:
    snap_bad = SimpleNamespace(
        broker_symbol="BADUSD",
        category=SimpleNamespace(value="FOREX"),
        is_tradable=False,
        status=SimpleNamespace(value="MARKET_CLOSED"),
        exclusion_reasons=["Market closed"],
        bid=None,
        ask=None,
        spread_points=None,
        quote_timestamp_utc=None,
    )
    fake_services = SimpleNamespace(
        scanner=SimpleNamespace(
            run_scan_cycle=lambda: None,
            get_overview=lambda: SimpleNamespace(total_discovered=10, total_scanned=10),
            query_snapshots=lambda limit=250: (1, [snap_bad]),
        ),
        news_macro=SimpleNamespace(get_active_lockouts=lambda: []),
        execution=SimpleNamespace(mt5=None),
        risk_engine=SimpleNamespace(settings=SimpleNamespace(max_risk_per_trade_pct=1.0)),
    )
    eng = GlobalOpportunityEngine(fake_services)
    res = await eng.scan_all_markets(refresh_scanner=False)
    assert res.best_opportunity is None
    assert res.eligible_count == 0
    assert res.rejected_count == 1
    assert res.no_trade_reason is not None and "NO TRADE" in res.no_trade_reason


@pytest.mark.asyncio
async def test_ranking_and_signal_lifecycle_tracking() -> None:
    candles = [_FakeCandle(1.0700 + i * 0.0002) for i in range(80)]
    snap_ok = SimpleNamespace(
        broker_symbol="EURUSD",
        category=SimpleNamespace(value="FOREX"),
        is_tradable=True,
        status=SimpleNamespace(value="ACTIVE"),
        exclusion_reasons=[],
        bid=1.0860,
        ask=1.0861,
        spread_points=10.0,
        quote_timestamp_utc=datetime.now(UTC),
    )

    async def _eval_voting(sym: str, timeframe: str = "M15", candles: list | None = None):
        vote = SimpleNamespace(contributing_strategies=["TREND_PULLBACK"])
        intent = SimpleNamespace(direction=SimpleNamespace(value="BUY"), confidence=0.82)
        return vote, intent

    async def _run_ai(sym: str, timeframe: str = "M15"):
        return {
            "consensus": {"direction": "BUY"},
            "agents": [{}] * 15,
            "regime": {"regime": "TRENDING"},
        }

    fake_services = SimpleNamespace(
        scanner=SimpleNamespace(
            run_scan_cycle=lambda: None,
            get_overview=lambda: SimpleNamespace(total_discovered=100, total_scanned=50),
            query_snapshots=lambda limit=250: (1, [snap_ok]),
        ),
        chart_ta=SimpleNamespace(get_candles=lambda sym, tf, count=120: candles),
        strategies=SimpleNamespace(evaluate_voting=_eval_voting),
        ai_engine=SimpleNamespace(run_full_intelligence=_run_ai),
        news_macro=SimpleNamespace(get_active_lockouts=lambda: []),
        execution=SimpleNamespace(
            mt5=SimpleNamespace(
                symbol_info=lambda s: SimpleNamespace(
                    digits=5,
                    trade_tick_size=0.00001,
                    trade_tick_value=1.0,
                    volume_min=0.01,
                    volume_max=50.0,
                    volume_step=0.01,
                ),
                get_account_info=lambda: SimpleNamespace(currency="USD", equity=100000.0),
                symbol_info_tick=lambda s: SimpleNamespace(bid=1.0860, ask=1.0861),
            )
        ),
        risk_engine=SimpleNamespace(settings=SimpleNamespace(max_risk_per_trade_pct=1.0)),
    )
    # 1. Fail-closed check: without calibrated quant intelligence, EURUSD stays in research_candidates (never promoted).
    eng_strict = GlobalOpportunityEngine(fake_services)
    res_uncal = await eng_strict.scan_all_markets(refresh_scanner=False)
    assert res_uncal.best_opportunity is None
    assert len(res_uncal.research_candidates) == 1
    assert res_uncal.research_candidates[0].symbol == "EURUSD"

    # 2. With calibrated positive-EV regime-compatible quant intelligence, EURUSD qualifies and lifecycle tracks.
    fake_services.quant_research = SimpleNamespace(
        evaluate_candidate_quant=lambda **kwargs: {
            "availability_status": "AVAILABLE",
            "data_valid": True,
            "calibration_status": "CALIBRATED",
            "model_version": "TEST_FIXTURE_v1",
            "calibrated_probability": 0.85,
            "raw_probability": 0.83,
            "expected_net_value_r": 0.42,
            "regime": "STRONG_UPTREND",
            "regime_compatible": True,
            "meta_decision": "APPROVE_CANDIDATE",
            "talib_parity_status": "PASSED",
            "training_audit": {"labeled_examples": 60},
        }
    )
    eng = GlobalOpportunityEngine(fake_services)
    res = await eng.scan_all_markets(refresh_scanner=False)
    assert res.best_opportunity is not None
    assert res.best_opportunity.symbol == "EURUSD"
    assert res.best_opportunity.qualification_status == "QUALIFIED_OPPORTUNITY"
    assert res.best_opportunity.signal_class in (
        SignalClassification.STRONG_BUY,
        SignalClassification.BUY,
    )
    assert res.best_opportunity.stop_loss < res.best_opportunity.entry_price
    assert res.best_opportunity.take_profit_1 > res.best_opportunity.entry_price
    assert len(eng.tracked_signals) == 1

    # Simulate expiry
    eng.tracked_signals[0].generated_at_utc = datetime.now(UTC) - timedelta(hours=5)
    eng.update_signal_lifecycle()
    assert eng.tracked_signals[0].lifecycle_state == SignalLifecycleState.EXPIRED
