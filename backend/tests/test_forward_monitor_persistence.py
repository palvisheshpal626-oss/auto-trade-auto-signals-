"""Cycle 07: Isolated tests for ForwardTestMonitor market-open preflight & restart persistence."""

from __future__ import annotations

from pathlib import Path

from app.autonomous.forward_monitor import FROZEN_SHA256, ForwardTestMonitor
from app.persistence.sqlite_store import SQLiteStore


def test_forward_monitor_market_open_preflight_and_restart_recovery(tmp_path: Path) -> None:
    db = SQLiteStore(db_path=tmp_path / "fwd_test.db")
    db.initialize()
    mon = ForwardTestMonitor(sqlite_store=db)

    base_health = {
        "execution_mode": "MT5_DEMO",
        "mt5_connected": True,
        "allow_live_execution": False,
    }

    # 1. Must NOT infer market-open from trade_mode=4 when tick is stale
    closed_res = mon.run_market_open_preflight(
        exec_health=base_health,
        tick_bid=3647.33,
        tick_ask=3647.56,
        tick_age_seconds=27000.0,
        h1_bar_age_seconds=30000.0,
        h1_bars_count=200,
        trade_mode=4,
        spread_points=23.0,
        contract_size=100.0,
        tick_size=0.01,
        tick_value=1.0,
        reconciliation_discrepancies=0,
        strategy_registered=True,
    )
    assert closed_res["passed"] is False
    assert closed_res["market_open"] is False
    assert closed_res["sha256"] == FROZEN_SHA256
    assert closed_res["sha256_match"] is True

    # 2. Test/preflight rejections must NOT pollute genuine strategy counters
    mon.record_observation(
        bar_timestamp_utc="2026-12-19T06:00:00Z",
        direction="BUY",
        is_test_preflight=True,
        m18_approved=False,
    )
    assert mon.counters.test_preflight_rejections == 1
    assert mon.counters.m18_rejections == 0
    assert mon.counters.market_observations == 0

    # 3. Valid market-open preflight + genuine HOLD observation
    open_res = mon.run_market_open_preflight(
        exec_health=base_health,
        tick_bid=3647.33,
        tick_ask=3647.56,
        tick_age_seconds=1.2,
        h1_bar_age_seconds=600.0,
        h1_bars_count=200,
        trade_mode=4,
        spread_points=23.0,
        contract_size=100.0,
        tick_size=0.01,
        tick_value=1.0,
        reconciliation_discrepancies=0,
        strategy_registered=True,
    )
    assert open_res["passed"] is True
    assert open_res["market_open"] is True
    mon.record_observation(
        bar_timestamp_utc="2026-12-21T01:00:00Z",
        direction="HOLD",
        is_test_preflight=False,
    )

    # 4. Simulated restart recovery against the same SQLite store
    mon_restarted = ForwardTestMonitor(sqlite_store=db)
    assert mon_restarted.counters.test_preflight_rejections == 1
    assert mon_restarted.counters.market_observations == 1
    assert mon_restarted.counters.hold_decisions == 1
    assert mon_restarted.counters.m18_rejections == 0
    assert mon_restarted.counters.last_preflight_passed is True


def test_cycle08_state_transitions_duplicate_guard_and_hash_mismatch(tmp_path: Path) -> None:
    """Cycle 08: Closed->Open->Closed transitions, MT5 disconnect, duplicate bar & hash mismatch."""
    db = SQLiteStore(db_path=tmp_path / "fwd_c08.db")
    db.initialize()
    mon = ForwardTestMonitor(sqlite_store=db)

    ok_health = {
        "execution_mode": "MT5_DEMO",
        "mt5_connected": True,
        "allow_live_execution": False,
    }
    common = dict(
        tick_bid=3647.33,
        tick_ask=3647.56,
        h1_bars_count=200,
        trade_mode=4,
        spread_points=23.0,
        contract_size=100.0,
        tick_size=0.01,
        tick_value=1.0,
        reconciliation_discrepancies=0,
        strategy_registered=True,
    )

    # 1. Closed market -> WAITING_FOR_MARKET
    r1 = mon.run_market_open_preflight(
        exec_health=ok_health, tick_age_seconds=27000.0, h1_bar_age_seconds=30000.0, **common
    )
    assert r1["monitor_state"] == "WAITING_FOR_MARKET"
    assert r1["market_open"] is False

    # 2. Automatic transition to READY when market opens
    r2 = mon.run_market_open_preflight(
        exec_health=ok_health, tick_age_seconds=1.5, h1_bar_age_seconds=300.0, **common
    )
    assert r2["monitor_state"] == "READY"
    assert r2["market_open"] is True
    assert r2["passed"] is True

    # 3. Duplicate-bar prevention (same H1 bar timestamp must not record twice)
    first = mon.record_observation(bar_timestamp_utc="2026-12-21T02:00:00Z", direction="BUY", m18_approved=True, m19_attempted=True, broker_confirmed=True)
    dup = mon.record_observation(bar_timestamp_utc="2026-12-21T02:00:00Z", direction="BUY", m18_approved=True, m19_attempted=True, broker_confirmed=True)
    assert first is True
    assert dup is False
    assert mon.counters.broker_confirmed_executions == 1

    # 4. H1 bar staleness while tick is fresh -> PAUSED_STALE_DATA
    r3 = mon.run_market_open_preflight(
        exec_health=ok_health, tick_age_seconds=1.5, h1_bar_age_seconds=9000.0, **common
    )
    assert r3["monitor_state"] == "PAUSED_STALE_DATA"
    assert r3["passed"] is False

    # 5. MT5 disconnection -> PAUSED_MT5_DISCONNECTED, then recovery -> READY
    r4 = mon.run_market_open_preflight(
        exec_health={**ok_health, "mt5_connected": False},
        tick_age_seconds=None,
        h1_bar_age_seconds=None,
        **{k: v for k, v in common.items()},
    )
    assert r4["monitor_state"] == "PAUSED_MT5_DISCONNECTED"
    r5 = mon.run_market_open_preflight(
        exec_health=ok_health, tick_age_seconds=1.0, h1_bar_age_seconds=120.0, **common
    )
    assert r5["monitor_state"] == "READY"

    # 6. Strategy hash mismatch -> BLOCKED_HASH_MISMATCH
    r6 = mon.run_market_open_preflight(
        exec_health=ok_health,
        tick_age_seconds=1.0,
        h1_bar_age_seconds=120.0,
        sha256_override="0000000000000000000000000000000000000000000000000000000000000000",
        **common,
    )
    assert r6["monitor_state"] == "BLOCKED_HASH_MISMATCH"
    assert r6["sha256_match"] is False
    assert r6["passed"] is False

    # 7. Open market -> closed market transition
    r7 = mon.run_market_open_preflight(
        exec_health=ok_health, tick_age_seconds=600.0, h1_bar_age_seconds=600.0, **common
    )
    assert r7["monitor_state"] == "WAITING_FOR_MARKET"


import asyncio
from types import SimpleNamespace
import pytest


@pytest.mark.asyncio
async def test_cycle09_independent_worker_duplicate_prevention_and_sqlite_failure(tmp_path: Path) -> None:
    """Cycle 09: Independent worker heartbeat, duplicate prevention, stale heartbeat & SQLite failure."""
    db = SQLiteStore(db_path=tmp_path / "fwd_c09.db")
    db.initialize()
    mon = ForwardTestMonitor(sqlite_store=db)

    fake_services = SimpleNamespace(
        execution=SimpleNamespace(
            get_health=lambda: {"execution_mode": "MT5_DEMO", "mt5_connected": True, "allow_live_execution": False},
            get_reconciliation_status=lambda: {"discrepancies": []},
            mt5=SimpleNamespace(is_connected=False),
        ),
        strategies=SimpleNamespace(registry=SimpleNamespace(get=lambda sid: True if sid == "VOL_EXPANSION_BREAKOUT" else None)),
    )

    s1 = await mon.start_worker(fake_services, interval_seconds=0.05)
    s2 = await mon.start_worker(fake_services, interval_seconds=0.05)
    assert s1["started"] is True and s1["already_running"] is False
    assert s2["started"] is True and s2["already_running"] is True

    await asyncio.sleep(0.15)
    assert mon.counters.worker_running is True
    assert mon.counters.last_heartbeat_utc is not None
    assert mon.counters.last_successful_eval_utc is not None
    assert mon.is_worker_healthy(max_heartbeat_age_seconds=10.0) is True

    # Simulate SQLite write failure -> fails closed without crashing worker
    class _BrokenSQLite:
        def transaction(self):
            raise RuntimeError("disk full")

    mon.sqlite = _BrokenSQLite()
    ok = mon.persist()
    assert ok is False
    assert mon.counters.last_db_write_ok is False
    assert mon.is_worker_healthy() is False

    await mon.stop_worker()
    assert mon.counters.worker_running is False
