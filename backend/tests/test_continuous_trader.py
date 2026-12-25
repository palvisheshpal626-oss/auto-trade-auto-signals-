"""Acceptance tests for Continuous Autonomous Trading Mode & exact risk sizing."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.fund_manager.engine import AutonomousFundManager
from app.fund_manager.models import FundManagerState, RiskProfileName
from app.risk.models import RiskSettings
from app.risk.rules import DynamicPositionSizer


def test_dynamic_sizer_uses_broker_tick_value_for_jpy_and_chf() -> None:
    sizer = DynamicPositionSizer()
    settings = RiskSettings(max_risk_per_trade_pct=0.4)
    # GBPCHF: tick_size=1e-5, tick_value=1.1473, sl_dist=0.00074 (7.4 pips)
    res_chf = sizer.calculate(
        symbol="GBPCHF",
        equity=97821.83,
        entry_price=1.11421,
        stop_loss=1.11347,
        spec={
            "contract_size": 100000.0,
            "pip_size": 0.0001,
            "point_size": 0.00001,
            "tick_size": 0.00001,
            "tick_value": 1.147289,
            "cost_source": "BROKER_SPEC",
        },
        settings=settings,
    )
    assert res_chf.estimated_loss_at_sl <= 97821.83 * 0.004 + 1.0
    assert 4.0 <= res_chf.calculated_lots <= 5.0

    # NZDJPY: tick_size=0.001, tick_value=0.6169, sl_dist=0.083 (8.3 pips)
    res_jpy = sizer.calculate(
        symbol="NZDJPY",
        equity=97821.83,
        entry_price=86.106,
        stop_loss=86.189,
        spec={
            "contract_size": 100000.0,
            "pip_size": 0.01,
            "point_size": 0.001,
            "tick_size": 0.001,
            "tick_value": 0.616903,
            "cost_source": "BROKER_SPEC",
        },
        settings=settings,
    )
    assert res_jpy.estimated_loss_at_sl <= 97821.83 * 0.004 + 1.0
    assert 6.5 <= res_jpy.calculated_lots <= 8.5


@pytest.mark.asyncio
async def test_continuous_loop_safety_halt_and_closed_trade_rescan() -> None:
    pos_open = SimpleNamespace(
        position_ticket=59864190175,
        symbol="GBPCHF",
        direction="BUY",
        volume=14.67,
        entry_price=1.11421,
        stop_loss=1.11347,
        status="OPEN",
        opened_at_utc=None,
    )
    positions_dict: dict[int, object] = {59864190175: pos_open}

    mt5 = SimpleNamespace(
        health_check=lambda: {
            "status": "connected",
            "account": {
                "login": 5060453829,
                "trade_mode": "DEMO",
                "currency": "USD",
                "equity": 97821.83,
                "balance": 98296.07,
                "margin_free": 49571.41,
                "margin": 48250.42,
            },
        },
        get_trade_constants=lambda: {"ORDER_TYPE_BUY": 0, "ORDER_TYPE_SELL": 1},
        order_calc_profit=lambda act, sym, vol, op, sl: -1245.53 if sym == "GBPCHF" else -10.0,
        symbol_info=lambda sym: SimpleNamespace(trade_tick_size=1e-5, trade_tick_value=1.147),
        get_account_info=lambda: {"equity": 97821.83, "margin_free": 49571.41},
    )
    exe = SimpleNamespace(
        settings=SimpleNamespace(
            execution_mode=SimpleNamespace(value="MT5_DEMO"), allow_live_execution=False
        ),
        mt5=mt5,
        positions=positions_dict,
        orders={},
        trades={},
        risk_engine=SimpleNamespace(
            get_overview=lambda: {"global_emergency_stop": False, "rules_count": 25}
        ),
        reconcile_once=lambda: None,
    )
    opp = SimpleNamespace(
        latest_scan=None,
        scan_all_markets=lambda **kw: _async_val(
            SimpleNamespace(
                scan_id="gscan-test",
                total_discovered=100,
                total_scanned=50,
                eligible_count=0,
                rejected_count=50,
                best_opportunity=None,
                ranked_opportunities=[],
            )
        ),
    )
    services = SimpleNamespace(execution=exe, opportunities=opp, strategies=None, sqlite=None)
    fm = AutonomousFundManager(services)
    fm.set_risk_profile(RiskProfileName.CONSERVATIVE)

    # Cycle 1: oversized GBPCHF triggers CRITICAL RISK WARNING and blocks new entries
    res1 = await fm.run_single_cycle(allow_execution=True)
    assert res1["status"] == "NO_TRADE"
    assert any("CRITICAL RISK WARNING" in w for w in fm.critical_risk_warnings)

    # Simulate position closed on broker -> Cycle 2 detects closure and triggers immediate next scan
    positions_dict.clear()
    await fm.run_single_cycle(allow_execution=True)
    assert fm._close_triggered_immediate_scan is True

    # Safety halt if LIVE mode is ever detected
    exe.settings.allow_live_execution = True
    res_halt = await fm.start_auto()
    assert res_halt["started"] is False
    assert fm.state == FundManagerState.SAFETY_HALT


async def _async_val(v: object) -> object:
    return v
