"""Tests for PnL Reset, Period PnL Reporting, Persistent Snapshots, and Configurable Hunter Threshold."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.execution.pnl_reporting import (
    build_period_pnl_report,
    compare_pnl_snapshots,
    get_pnl_snapshot,
    list_pnl_snapshots,
    reset_pnl_reporting_period,
)
from app.opportunities.engine import GlobalOpportunityEngine
from app.opportunities.hunter import OpportunityHunterConfig, evaluate_80pct_gate
from app.persistence.sqlite_store import SQLiteStore


class _FakeMT5:
    def __init__(self, deals: list[dict], connected: bool = True) -> None:
        self._deals = deals
        self._connected = connected

    def health_check(self) -> dict:
        return {"status": "connected" if self._connected else "disconnected"}

    def history_deals_get(self, _d1: datetime, _d2: datetime) -> list[dict] | None:
        return list(self._deals) if self._connected else None

    def get_account_info(self) -> dict | None:
        return {"balance": 100000.0, "equity": 100250.0} if self._connected else None


def _make_services(tmp_path, deals: list[dict], open_positions: list[dict] | None = None, connected: bool = True):
    db_path = tmp_path / "test_pnl.db"
    sqlite = SQLiteStore(db_path)
    sqlite.initialize()
    positions = {
        str(i): SimpleNamespace(**p, status="OPEN")
        for i, p in enumerate(open_positions or [])
    }
    exe = SimpleNamespace(
        mt5=_FakeMT5(deals, connected=connected),
        trades=[],
        positions=positions,
        orders={},
    )
    return SimpleNamespace(sqlite=sqlite, execution=exe), db_path


def test_pnl_periods_partial_fills_costs_and_floating_separation(tmp_path):
    now = datetime(2026, 12, 18, 12, 0, 0, tzinfo=UTC)
    # Position 101: 12h ago (LAST_24H), partial fills (2 OUT deals on same position_id)
    # Position 102: 36h ago (LAST_2D, not LAST_24H)
    # Position 103: 72h ago (LAST_4D, not LAST_2D)
    # Position 104: 120h ago (ALL_TIME only, not LAST_4D)
    deals = [
        {"ticket": 1, "position_id": 101, "symbol": "EURUSD", "type": 0, "entry": 0, "volume": 0.2, "price": 1.10, "profit": 0.0, "commission": -1.4, "swap": 0.0, "fee": 0.0, "time": int((now - timedelta(hours=13)).timestamp())},
        {"ticket": 2, "position_id": 101, "symbol": "EURUSD", "type": 1, "entry": 1, "volume": 0.1, "price": 1.11, "profit": 50.0, "commission": -0.7, "swap": -0.5, "fee": -0.1, "time": int((now - timedelta(hours=12, minutes=10)).timestamp())},
        {"ticket": 3, "position_id": 101, "symbol": "EURUSD", "type": 1, "entry": 1, "volume": 0.1, "price": 1.11, "profit": 50.0, "commission": -0.7, "swap": -0.5, "fee": -0.1, "time": int((now - timedelta(hours=12)).timestamp())},
        {"ticket": 4, "position_id": 102, "symbol": "GBPUSD", "type": 0, "entry": 0, "volume": 0.1, "price": 1.25, "profit": 0.0, "commission": -0.7, "swap": 0.0, "fee": 0.0, "time": int((now - timedelta(hours=37)).timestamp())},
        {"ticket": 5, "position_id": 102, "symbol": "GBPUSD", "type": 1, "entry": 1, "volume": 0.1, "price": 1.24, "profit": -40.0, "commission": -0.7, "swap": -0.2, "fee": 0.0, "time": int((now - timedelta(hours=36)).timestamp())},
        {"ticket": 6, "position_id": 103, "symbol": "USDJPY", "type": 1, "entry": 1, "volume": 0.1, "price": 150.0, "profit": 80.0, "commission": -1.0, "swap": 0.0, "fee": 0.0, "time": int((now - timedelta(hours=72)).timestamp())},
        {"ticket": 7, "position_id": 104, "symbol": "AUDUSD", "type": 1, "entry": 1, "volume": 0.1, "price": 0.65, "profit": 20.0, "commission": -1.0, "swap": 0.0, "fee": 0.0, "time": int((now - timedelta(hours=120)).timestamp())},
    ]
    services, db_path = _make_services(tmp_path, deals, open_positions=[{"floating_pnl": 250.0}])

    r24 = build_period_pnl_report(services, "LAST_24H", now_utc=now)
    assert r24["total_closed_trades"] == 1  # partial fills on pos 101 counted as 1 trade
    assert r24["realized_gross_profit"] == 100.0
    assert r24["commission"] == -2.8
    assert r24["swap"] == -1.0
    assert r24["fees"] == -0.2
    assert r24["realized_net_pnl"] == 96.0
    assert r24["floating_pnl"] == 250.0  # separate from realized_net_pnl

    r2d = build_period_pnl_report(services, "LAST_2D", now_utc=now)
    assert r2d["total_closed_trades"] == 2
    assert r2d["realized_net_pnl"] == round(96.0 + (-41.6), 2)

    r4d = build_period_pnl_report(services, "LAST_4D", now_utc=now)
    assert r4d["total_closed_trades"] == 3
    assert r4d["realized_net_pnl"] == round(96.0 - 41.6 + 79.0, 2)

    r_all = build_period_pnl_report(services, "ALL_TIME", now_utc=now)
    assert r_all["total_closed_trades"] == 4

    # Reset PnL archives snapshot, preserves ALL_TIME, and starts new SINCE_LAST_RESET baseline
    res = reset_pnl_reporting_period(services, now_utc=now)
    assert res["reset_completed"] is True
    snap_id = res["archived_snapshot"]["snapshot_id"]
    assert res["archived_snapshot"]["total_closed_trades"] == 4
    assert res["current_period"]["total_closed_trades"] == 0
    assert build_period_pnl_report(services, "ALL_TIME", now_utc=now)["total_closed_trades"] == 4

    # Simulate restart with fresh SQLiteStore
    sqlite2 = SQLiteStore(db_path)
    sqlite2.initialize()
    snaps = list_pnl_snapshots(sqlite2)
    assert len(snaps) == 1
    assert snaps[0]["snapshot_id"] == snap_id
    detail = get_pnl_snapshot(sqlite2, snap_id)
    assert detail is not None and len(detail["trades"]) == 4

    # Second reset + comparison
    res2 = reset_pnl_reporting_period(services, now_utc=now + timedelta(hours=1))
    cmp_res = compare_pnl_snapshots(sqlite2, snap_id, res2["archived_snapshot"]["snapshot_id"])
    assert cmp_res is not None
    assert cmp_res["deltas"]["trades_delta"] == -4


def test_pnl_missing_broker_history_shows_unavailable(tmp_path):
    services, _ = _make_services(tmp_path, deals=[], connected=False)
    rep = build_period_pnl_report(services, "LAST_24H")
    assert rep["data_status"] == "UNAVAILABLE"
    assert rep["data_warning"] is not None


def test_hunter_configurable_threshold_persistence_and_gates(tmp_path):
    sqlite = SQLiteStore(tmp_path / "test_hunter.db")
    sqlite.initialize()
    services = SimpleNamespace(sqlite=sqlite)
    eng = GlobalOpportunityEngine(services)

    # Default is 80%
    assert eng.hunter_config.min_calibrated_win_probability == 0.80

    # Below 80% requires explicit confirmation
    with pytest.raises(ValueError, match="Lowering the minimum calibrated probability"):
        eng.save_hunter_config({"min_calibrated_win_probability": 0.70})

    # Confirmed save persists across restart
    eng.save_hunter_config({"min_calibrated_win_probability": 0.70, "confirm_below_80": True})
    assert eng.hunter_config.live_execution_enabled is False
    assert eng.hunter_config.execution_mode == "MT5_DEMO"

    eng2 = GlobalOpportunityEngine(services)
    eng2.load_hunter_config()
    assert eng2.hunter_config.min_calibrated_win_probability == 0.70

    # Gate evaluation: 75% passes 70% threshold, fails 80% threshold
    cand_75 = {
        "symbol": "EURUSD",
        "direction": "BUY",
        "selected_strategy": "TF_01",
        "signal_freshness_sec": 10.0,
        "quant_intelligence": {
            "calibration_status": "CALIBRATED",
            "model_version": "meta_rf_sigmoid_v1",
            "calibrated_probability": 0.75,
            "raw_probability": 0.76,
            "expected_net_value_r": 0.45,
            "training_audit": {"labeled_examples": 60},
            "regime_compatible": True,
            "data_valid": True,
        },
    }
    res_80 = evaluate_80pct_gate(cand_75, OpportunityHunterConfig(min_calibrated_win_probability=0.80))
    assert res_80.passed is False
    assert res_80.decision == "REJECT"
    assert res_80.configured_threshold == 0.80

    res_70 = evaluate_80pct_gate(cand_75, eng2.hunter_config)
    assert res_70.passed is True
    assert res_70.decision == "HIGH_CONFIDENCE_QUALIFIED"
    assert res_70.configured_threshold == 0.70
    # Historical decision retains 0.80 threshold
    assert res_80.configured_threshold == 0.80

    # Lower threshold (50%) NEVER bypasses invalid calibration, insufficient samples, or negative ENV
    cand_uncal = {**cand_75, "quant_intelligence": {**cand_75["quant_intelligence"], "calibration_status": "UNCALIBRATED", "calibrated_probability": None}}
    assert evaluate_80pct_gate(cand_uncal, OpportunityHunterConfig(min_calibrated_win_probability=0.50)).decision == "ABSTAIN"

    cand_small = {**cand_75, "quant_intelligence": {**cand_75["quant_intelligence"], "training_audit": {"labeled_examples": 5}}}
    assert evaluate_80pct_gate(cand_small, OpportunityHunterConfig(min_calibrated_win_probability=0.50)).decision == "ABSTAIN"

    cand_neg_ev = {**cand_75, "quant_intelligence": {**cand_75["quant_intelligence"], "expected_net_value_r": -0.20}}
    assert evaluate_80pct_gate(cand_neg_ev, OpportunityHunterConfig(min_calibrated_win_probability=0.50)).decision == "REJECT"
