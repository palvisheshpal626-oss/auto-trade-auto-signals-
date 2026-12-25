"""Tests for Module 1-15 AI Autonomous Fund Manager, Performance & Projections."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.execution.models import ExecutionMode
from app.fund_manager.allocator import StrategyAllocator
from app.fund_manager.engine import AutonomousFundManager
from app.fund_manager.models import (
    FundManagerState,
    PerformanceFilter,
    ProjectionRequest,
    RiskProfileConfig,
    RiskProfileName,
)
from app.fund_manager.performance import (
    build_performance_report,
    run_profit_projection,
    wilson_ci_95,
)


def _mock_services(closed_trades=None, open_positions=None):
    trades = closed_trades or []
    positions = {i: p for i, p in enumerate(open_positions or [], start=1)}
    exe = SimpleNamespace(
        settings=SimpleNamespace(execution_mode=ExecutionMode.MT5_DEMO, allow_live_execution=False),
        mt5=SimpleNamespace(
            health_check=lambda: {
                "status": "connected",
                "account": {
                    "login": 5060453829,
                    "server": "MetaQuotes-Demo",
                    "currency": "USD",
                    "balance": 100000.0,
                    "equity": 100050.0,
                    "margin_free": 99500.0,
                    "margin": 500.0,
                },
            },
            get_account_info=lambda: {
                "balance": 100000.0,
                "equity": 100050.0,
                "margin_free": 99500.0,
                "margin": 500.0,
                "currency": "USD",
            },
        ),
        positions=positions,
        orders={},
        trades=trades,
        risk_engine=SimpleNamespace(
            get_overview=lambda: {"global_emergency_stop": False, "rules_count": 25},
            activate_kill_switch=lambda **kwargs: None,
        ),
        pos_manager=SimpleNamespace(close_position=lambda p, reason="": (True, "CLOSED")),
    )
    return SimpleNamespace(
        execution=exe,
        strategies=SimpleNamespace(
            registry=SimpleNamespace(list_strategies=lambda enabled_only=True: [])
        ),
        opportunities=SimpleNamespace(latest_scan=None),
        sqlite=None,
    )


@pytest.mark.asyncio
async def test_fund_manager_state_machine_and_close_all_confirmation():
    svcs = _mock_services(
        open_positions=[
            SimpleNamespace(
                position_ticket=101,
                symbol="EURUSD",
                status="OPEN",
                floating_pnl=12.0,
                configured_sl_money=50.0,
            )
        ]
    )
    fm = AutonomousFundManager(svcs)
    await fm.start()
    assert fm.state == FundManagerState.STOPPED

    res_start = await fm.start_auto()
    assert res_start["started"] is True
    assert fm.auto_enabled is True

    res_pause = await fm.pause_auto()
    assert res_pause["paused"] is True
    assert fm.state == FundManagerState.PAUSED

    res_resume = await fm.resume_auto()
    assert res_resume["paused"] is False

    # Close all requires explicit confirm=True
    c_no = await fm.close_all_positions(confirm=False)
    assert c_no["closed"] is False
    assert c_no["requires_confirmation"] is True

    c_yes = await fm.close_all_positions(confirm=True)
    assert c_yes["closed"] is True
    assert c_yes["closed_tickets"] == [101]

    await fm.stop_auto()
    assert fm.state == FundManagerState.STOPPED
    assert fm.auto_enabled is False


def test_allocator_correlation_and_risk_guards():
    alloc = StrategyAllocator()
    prof = RiskProfileConfig(
        profile=RiskProfileName.BALANCED, risk_per_trade_pct=0.75, max_correlation_cluster=2
    )
    open_pos = [
        SimpleNamespace(symbol="EURUSD", status="OPEN"),
        SimpleNamespace(symbol="EURGBP", status="OPEN"),
    ]
    # Zero monetary risk rejected
    ok_zero, _ = alloc.check_correlation_and_budget("AUDUSD", [], 100000.0, 99000.0, prof, 0.0)
    assert ok_zero is False

    # Correlated currency cluster (EUR appears in 2 open positions) rejected
    ok_corr, msg = alloc.check_correlation_and_budget(
        "EURJPY", open_pos, 100000.0, 99000.0, prof, 500.0
    )
    assert ok_corr is False
    assert "Correlation" in msg


def test_performance_intelligence_wilson_ci_and_projections():
    now = datetime.now(UTC)
    trades = [
        SimpleNamespace(
            trade_id=f"t{i}",
            symbol="EURUSD",
            asset_class="FOREX",
            strategy_id="TF_01" if i % 2 == 0 else "MR_01",
            timeframe="M15",
            regime="TRENDING",
            session="OPEN",
            realized_pnl=150.0 if i % 3 != 0 else -80.0,
            commission=2.0,
            swap=0.0,
            spread_cost=1.5,
            slippage_cost=0.5,
            risk_amount=100.0,
            holding_seconds=600,
            closed_at_utc=now,
        )
        for i in range(1, 13)
    ]
    svcs = _mock_services(closed_trades=trades)
    rep = build_performance_report(svcs, PerformanceFilter(account_mode="MT5_DEMO"))
    assert rep.total_trades == 12
    assert rep.winning_trades == 8
    assert rep.losing_trades == 4
    assert rep.unrealized_pnl == 50.0
    assert rep.sample_reliable is False  # < 30 trades
    ci_l, ci_h = wilson_ci_95(8, 12)
    assert 30.0 < ci_l < rep.win_rate_pct < ci_h <= 100.0
    assert len(rep.strategy_comparison) == 2

    proj = run_profit_projection(
        svcs, ProjectionRequest(initial_capital=10000.0, account_mode="MT5_DEMO")
    )
    assert proj.is_hypothetical is True
    assert len(proj.scenarios) == 3
    assert len(proj.scenarios[0].horizons) == 5
    assert proj.monte_carlo.simulations == 500
