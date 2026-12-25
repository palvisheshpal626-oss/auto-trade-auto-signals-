"""Tests for Full Autonomous Mode Master Controller lifecycle, preflight, and safety."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.autonomous.controller import AutonomousMasterController, MasterControllerState
from app.persistence.sqlite_store import SQLiteStore


def _make_mock_services(tmp_path, *, mt5_connected: bool = True, live_mode: bool = False):
    sqlite = SQLiteStore(tmp_path / "auto_master.db")
    sqlite.initialize()
    kill_calls = []

    class _Risk:
        def get_overview(self):
            return {"global_emergency_stop": False, "rules_count": 25}

        def activate_kill_switch(self, scope: str, reason: str):
            kill_calls.append((scope, reason))

    class _FM:
        def __init__(self):
            self.auto_enabled = False
            self.paused = False
            self.state = SimpleNamespace(value="STOPPED")

        async def start_auto(self, mode: str = "AUTONOMOUS_DEMO", confirm_demo: bool = True):
            self.auto_enabled = True
            self.paused = False
            self.state = SimpleNamespace(value="RUNNING")
            return {"started": True, "state": "RUNNING"}

        def pause(self):
            self.paused = True
            self.state = SimpleNamespace(value="PAUSED")

        def resume(self):
            self.paused = False
            self.state = SimpleNamespace(value="RUNNING")

        async def stop(self):
            self.auto_enabled = False
            self.state = SimpleNamespace(value="STOPPED")

        def get_overview(self):
            return {"state": self.state.value, "auto_enabled": self.auto_enabled}

    services = SimpleNamespace(
        sqlite=sqlite,
        mt5=SimpleNamespace(health_check=lambda: {"status": "connected" if mt5_connected else "disconnected"}),
        execution=SimpleNamespace(
            settings=SimpleNamespace(
                execution_mode=SimpleNamespace(value="MT5_LIVE" if live_mode else "MT5_DEMO"),
                allow_live_execution=live_mode,
            ),
            risk_engine=_Risk(),
        ),
        scanner=SimpleNamespace(get_overview=lambda: SimpleNamespace(model_dump=lambda mode="json": {"total_discovered": 100})),
        strategies=SimpleNamespace(registry=SimpleNamespace(all_strategies=lambda: [1, 2, 3])),
        opportunities=SimpleNamespace(get_hunter_status=lambda: {"state": "HUNTING", "config": {"min_calibrated_win_probability": 0.8}}),
        learning=SimpleNamespace(overview=lambda: {}, get_loss_lessons_summary=lambda: {}),
        news_macro=SimpleNamespace(articles=[]),
        fund_manager=_FM(),
        audit=SimpleNamespace(record=lambda **kw: None),
    )
    return services, kill_calls


@pytest.mark.asyncio
async def test_autonomous_preflight_blocks_disconnected_and_live_mode(tmp_path):
    svc_disc, _ = _make_mock_services(tmp_path, mt5_connected=False)
    ctrl = AutonomousMasterController(svc_disc)
    res = await ctrl.start()
    assert res["started"] is False
    assert ctrl.state == MasterControllerState.ERROR

    svc_live, _ = _make_mock_services(tmp_path, mt5_connected=True, live_mode=True)
    ctrl2 = AutonomousMasterController(svc_live)
    res2 = await ctrl2.start()
    assert res2["started"] is False
    assert ctrl2.state == MasterControllerState.ERROR


@pytest.mark.asyncio
async def test_autonomous_lifecycle_idempotency_and_emergency_stop(tmp_path):
    svc, kill_calls = _make_mock_services(tmp_path)
    ctrl = AutonomousMasterController(svc)

    s1 = await ctrl.start()
    assert s1["started"] is True
    assert ctrl.state == MasterControllerState.RUNNING

    # Idempotent second start
    s2 = await ctrl.start()
    assert s2["already_running"] is True

    p = await ctrl.pause()
    assert p["state"] == "PAUSED"

    r = await ctrl.resume()
    assert r["resumed"] is True
    assert ctrl.state == MasterControllerState.RUNNING

    st = await ctrl.stop()
    assert st["stopped"] is True
    assert ctrl.state == MasterControllerState.STOPPED

    # Session & events persisted
    assert len(ctrl.get_sessions()) == 1
    assert len(ctrl.get_events()) >= 4

    # Emergency stop requires confirmation
    with pytest.raises(ValueError, match="confirm=True"):
        await ctrl.emergency_stop(confirm=False)

    em = await ctrl.emergency_stop(confirm=True, reason="Test Emergency")
    assert em["emergency_stopped"] is True
    assert ctrl.state == MasterControllerState.EMERGENCY_STOP
    assert len(kill_calls) == 1
