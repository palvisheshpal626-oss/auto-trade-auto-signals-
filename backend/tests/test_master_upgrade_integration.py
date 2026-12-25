"""Integration tests for FundManager startup/modes, M03/M04 + SMC zone filtering, and instrument-specific money management."""

from types import SimpleNamespace

import pytest

from app.fund_manager.engine import AutonomousFundManager
from app.fund_manager.models import FundManagerState
from app.opportunities.engine import GlobalOpportunityEngine


class _DummyMT5:
    def __init__(self, connected: bool = True, amzd_mode: bool = False) -> None:
        self.connected = connected
        self.amzd_mode = amzd_mode

    def health_check(self) -> dict:
        return {
            "status": "connected" if self.connected else "disconnected",
            "account": self.get_account_info(),
        }

    def get_account_info(self) -> dict:
        return {"login": 5060453829, "trade_mode": "DEMO", "equity": 100000.0, "balance": 100000.0, "margin_free": 96000.0, "currency": "USD"}

    def positions_get(self):
        return []

    def symbol_info(self, symbol: str):
        if self.amzd_mode or symbol == "AMZD":
            return SimpleNamespace(
                digits=2,
                point=0.01,
                trade_stops_level=5,
                trade_freeze_level=0,
                trade_tick_size=0.01,
                trade_tick_value=0.01,
                trade_contract_size=1.0,
                volume_min=1.0,
                volume_max=1000000.0,
                volume_step=1.0,
            )
        return SimpleNamespace(
            digits=5,
            point=0.00001,
            trade_stops_level=0,
            trade_freeze_level=0,
            trade_tick_size=0.00001,
            trade_tick_value=1.0,
            trade_contract_size=100000.0,
            volume_min=0.01,
            volume_max=100.0,
            volume_step=0.01,
        )

    def get_trade_constants(self) -> dict[str, int]:
        return {"ORDER_TYPE_BUY": 0, "ORDER_TYPE_SELL": 1}

    def order_calc_profit(self, action: int, symbol: str, volume: float, price_open: float, price_close: float) -> float:
        if symbol == "AMZD":
            return -abs(price_open - price_close) * volume
        return -abs(price_open - price_close) * 100000.0 * volume

    def order_calc_margin(self, action: int, symbol: str, volume: float, price: float) -> float:
        if symbol == "AMZD":
            return price * volume
        return (price * 100000.0 * volume) / 100.0


@pytest.mark.asyncio
async def test_fund_manager_start_auto_modes_and_blockers() -> None:
    mt5_disc = _DummyMT5(connected=False)
    services_disc = SimpleNamespace(
        execution=SimpleNamespace(
            settings=SimpleNamespace(execution_mode=SimpleNamespace(value="MT5_DEMO"), allow_live_execution=False),
            mt5=mt5_disc,
            risk_engine=SimpleNamespace(get_overview=lambda: {"global_emergency_stop": False}),
            positions={},
            trades=[],
            orders={},
        ),
        sqlite=None,
    )
    fm_disc = AutonomousFundManager(services_disc)
    res_disc = await fm_disc.start_auto(mode="AUTONOMOUS_DEMO", confirm_demo=True)
    assert res_disc["started"] is False
    assert res_disc["blocker_code"] == "MT5_DISCONNECTED"
    assert res_disc["affected_module"] == "M01 MT5 Bridge"
    assert fm_disc.state == FundManagerState.SAFETY_HALT

    # Connected MT5 in SCAN_ONLY mode activates Hunter and reaches RUNNING with heartbeat
    opp_mock = SimpleNamespace(hunter_config=SimpleNamespace(hunter_enabled=False, auto_execute_demo=False))
    services_ok = SimpleNamespace(
        execution=SimpleNamespace(
            settings=SimpleNamespace(execution_mode=SimpleNamespace(value="MT5_DEMO"), allow_live_execution=False),
            mt5=_DummyMT5(connected=True),
            risk_engine=SimpleNamespace(get_overview=lambda: {"global_emergency_stop": False}),
            positions={},
            trades=[],
            orders={},
        ),
        opportunities=opp_mock,
        sqlite=None,
    )
    fm_ok = AutonomousFundManager(services_ok)
    res_ok = await fm_ok.start_auto(mode="SCAN_ONLY", confirm_demo=False)
    assert res_ok["started"] is True
    assert res_ok["state"] == "RUNNING"
    assert res_ok["operating_mode"] == "SCAN_ONLY"
    assert res_ok["worker_heartbeat_utc"] is not None
    assert opp_mock.hunter_config.hunter_enabled is True
    assert opp_mock.hunter_config.auto_execute_demo is False
    await fm_ok.stop_auto()


def test_amzd_equity_cfd_margin_and_sl_tp_invariants() -> None:
    mt5 = _DummyMT5(connected=True, amzd_mode=True)
    services = SimpleNamespace(
        mt5=mt5,
        execution=SimpleNamespace(mt5=mt5),
        risk_engine=SimpleNamespace(settings=SimpleNamespace(max_risk_per_trade_pct=0.75)),
        fund_manager=None,
    )
    engine = GlobalOpportunityEngine(services)
    calc = engine._compute_sl_tp_and_size("AMZD", "SELL", 8.29, atr_val=0.04)
    assert calc["tp1"] < 8.29 < calc["sl"]
    # Free margin cap (<= 25% of 96,000 = 24,000) prevents 53k margin over-allocation
    assert calc["estimated_margin"] is not None
    assert calc["estimated_margin"] <= 96000.0 * 0.25 + 10.0
    assert calc["risk_amt"] > 0
