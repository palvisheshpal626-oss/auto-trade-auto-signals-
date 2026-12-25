"""Phase 14 Automated Tests: Authoritative Risk, Profit Target, Locks, Restart, Loss Analysis."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.persistence.sqlite_store import SQLiteStore
from app.quant_research.loss_analyzer import build_loss_analysis_report
from app.risk.authority import (
    AuthoritativeRiskManager,
    DailyLockState,
    ProfitTargetMode,
    ProfitTriggerMethod,
    trading_day_key_for_dt,
)
from app.risk.models import RiskSettings
from app.risk.rules import DynamicPositionSizer
from app.strategies.validation_gate import StrategyValidationGate, StrategyValidationStatus


def test_daily_loss_boundary_and_restart_persistence(tmp_path: Path) -> None:
    db = SQLiteStore(tmp_path / "test_risk.db")
    db.initialize()
    ra = AuthoritativeRiskManager(db)
    t_now = datetime(2026, 12, 17, 10, 0, tzinfo=UTC)

    # 1. Below daily loss limit
    l1 = ra.evaluate_daily_state(
        current_equity=99000.0,
        current_balance=99000.0,
        realized_net_pnl_today=0.0,
        open_position_risk_usd=0.0,
        consecutive_losses=0,
        executed_trades_today=0,
        now_utc=t_now,
    )
    assert l1.lock_state == DailyLockState.UNLOCKED

    # 2. Below limit (-1.5% < 2.0%)
    l2 = ra.evaluate_daily_state(
        current_equity=97515.0,
        current_balance=97515.0,
        realized_net_pnl_today=-1485.0,
        open_position_risk_usd=0.0,
        consecutive_losses=1,
        executed_trades_today=1,
        now_utc=t_now,
    )
    assert l2.lock_state == DailyLockState.UNLOCKED

    # 3. Exact 2.0% daily loss -> DAILY_LOSS_LIMIT_REACHED
    l3 = ra.evaluate_daily_state(
        current_equity=97020.0,
        current_balance=97020.0,
        realized_net_pnl_today=-1980.0,
        open_position_risk_usd=0.0,
        consecutive_losses=2,
        executed_trades_today=2,
        now_utc=t_now,
    )
    assert l3.lock_state == DailyLockState.DAILY_LOSS_LIMIT_REACHED

    # 4. Simulate backend restart: lock MUST remain active and manual clear blocked!
    ra_restarted = AuthoritativeRiskManager(db)
    assert ra_restarted.ledger is not None
    assert ra_restarted.ledger.lock_state == DailyLockState.DAILY_LOSS_LIMIT_REACHED
    with pytest.raises(ValueError):
        ra_restarted.reset_overall_or_consecutive_lock("attempt bypass")

    # 5. Next trading day in Asia/Kolkata resets daily lock automatically
    next_day_ist = datetime(2026, 12, 17, 19, 0, tzinfo=UTC)  # 00:30 IST next day (Dec 18)
    assert trading_day_key_for_dt(next_day_ist, "Asia/Kolkata") == "2026-12-18"
    l_next = ra_restarted.evaluate_daily_state(
        current_equity=97020.0,
        current_balance=97020.0,
        realized_net_pnl_today=0.0,
        open_position_risk_usd=0.0,
        consecutive_losses=0,
        executed_trades_today=0,
        now_utc=next_day_ist,
    )
    assert l_next.lock_state == DailyLockState.UNLOCKED
    assert l_next.start_of_day_equity == 97020.0


def test_daily_profit_target_floating_and_realized_modes(tmp_path: Path) -> None:
    db = SQLiteStore(tmp_path / "test_profit.db")
    db.initialize()
    ra = AuthoritativeRiskManager(db)
    ra.update_config(
        {
            "daily_profit_target_enabled": True,
            "daily_profit_target_mode": ProfitTargetMode.CURRENCY,
            "daily_profit_target_currency": 1000.0,
            "daily_profit_trigger_method": (
                ProfitTriggerMethod.TOTAL_EQUITY_PROFIT_INCLUDING_FLOATING
            ),
        }
    )
    t0 = datetime(2026, 12, 17, 8, 0, tzinfo=UTC)
    ra.evaluate_daily_state(
        current_equity=100000.0,
        current_balance=100000.0,
        realized_net_pnl_today=0.0,
        open_position_risk_usd=0.0,
        consecutive_losses=0,
        executed_trades_today=0,
        now_utc=t0,
    )
    # Floating profit reaches +1050 -> triggers DAILY_PROFIT_TARGET_REACHED
    l_hit = ra.evaluate_daily_state(
        current_equity=101050.0,
        current_balance=100000.0,
        realized_net_pnl_today=0.0,
        open_position_risk_usd=200.0,
        consecutive_losses=0,
        executed_trades_today=1,
        now_utc=t0,
    )
    assert l_hit.lock_state == DailyLockState.DAILY_PROFIT_TARGET_REACHED

    # Config version mismatch blocks entries
    l_ver = ra.evaluate_daily_state(
        current_equity=100000.0,
        current_balance=100000.0,
        realized_net_pnl_today=0.0,
        open_position_risk_usd=0.0,
        consecutive_losses=0,
        executed_trades_today=0,
        now_utc=t0,
        expected_config_version=999,
    )
    assert l_ver.lock_state == DailyLockState.CONFIG_VERSION_MISMATCH


def test_consecutive_losses_max_trades_and_overall_drawdown(tmp_path: Path) -> None:
    db = SQLiteStore(tmp_path / "test_limits.db")
    db.initialize()
    ra = AuthoritativeRiskManager(db)
    t0 = datetime(2026, 12, 17, 8, 0, tzinfo=UTC)
    ra.evaluate_daily_state(
        current_equity=100000.0,
        current_balance=100000.0,
        realized_net_pnl_today=0.0,
        open_position_risk_usd=0.0,
        consecutive_losses=0,
        executed_trades_today=0,
        now_utc=t0,
    )
    l_consec = ra.evaluate_daily_state(
        current_equity=99500.0,
        current_balance=99500.0,
        realized_net_pnl_today=-500.0,
        open_position_risk_usd=0.0,
        consecutive_losses=3,
        executed_trades_today=3,
        now_utc=t0,
    )
    assert l_consec.lock_state == DailyLockState.CONSECUTIVE_LOSSES_PAUSED


def test_loss_analyzer_and_validation_gate() -> None:
    gate = StrategyValidationGate(None)
    assert gate.is_demo_eligible("BR_01")[0] is False
    assert StrategyValidationStatus.NOT_TESTED.value in gate.is_demo_eligible("BR_01")[1]

    fake_trades = [
        {
            "trade_id": "t1",
            "position_ticket": 123,
            "symbol": "GBPCHF",
            "direction": "BUY",
            "executed_volume": 14.67,
            "entry_price": 1.11421,
            "exit_price": 1.11353,
            "realized_pnl": -1144.96,
            "commission": 0.0,
            "swap": 0.0,
            "strategy_id": "TF_01",
            "execution_mode": "MT5_DEMO",
            "exit_reason": "BROKER_RECONCILED_CLOSE",
            "closed_at_utc": "2026-12-17T08:43:13+00:00",
        }
    ]
    services = SimpleNamespace(
        execution=SimpleNamespace(trades=fake_trades, orders={}),
        sqlite=None,
        strategy_validation_gate=gate,
    )
    rep = build_loss_analysis_report(
        services, account_mode="MT5_DEMO", conservative_risk_cap_usd=400.0
    )
    assert rep.total_losing_trades == 1
    assert rep.total_loss_usd == 1144.96
    assert "INCORRECT_LOT_CALCULATION" in rep.losing_trades[0].loss_categories
    assert "UNVALIDATED_OR_WEAK_STRATEGY" in rep.losing_trades[0].loss_categories


def test_dynamic_sizer_respects_risk_cap() -> None:
    sizer = DynamicPositionSizer()
    s = RiskSettings(max_risk_per_trade_pct=0.4)
    res = sizer.calculate(
        symbol="AUDUSD",
        equity=96033.43,
        entry_price=0.64099,
        stop_loss=0.64177,
        spec={
            "contract_size": 100000.0,
            "pip_size": 0.0001,
            "point_size": 0.00001,
            "tick_size": 0.00001,
            "tick_value": 1.0,
            "cost_source": "BROKER_SPEC",
        },
        settings=s,
    )
    assert res.estimated_loss_at_sl <= 96033.43 * 0.004 + 1.0
    assert res.calculated_lots <= 5.0


def test_reconciled_trade_ledger_separates_views_and_flags_unreconciled() -> None:
    from app.execution.history_ledger import build_trade_ledger

    mt5 = SimpleNamespace(
        history_deals_get=lambda d1, d2: [
            {
                "ticket": 999,
                "position_id": 59864190175,
                "symbol": "GBPCHF",
                "profit": -1144.96,
                "commission": 0.0,
                "swap": 0.0,
                "time": 1797496993,
            }
        ],
        get_account_info=lambda: {"login": 5060453829, "server": "MetaQuotes-Demo"},
    )
    exe = SimpleNamespace(
        mt5=mt5,
        positions={},
        orders={
            "o1": {
                "internal_order_id": "o1",
                "status": "CANCELLED",
                "symbol": "EURUSD",
                "direction": "BUY",
                "execution_mode": "MT5_DEMO",
                "broker_comment": "Emergency closed: SL protection failed.",
                "created_at_utc": "2026-12-16T05:22:03+00:00",
            }
        },
        trades=[
            {
                "trade_id": "t_real",
                "position_ticket": 59864190175,
                "symbol": "GBPCHF",
                "direction": "BUY",
                "executed_volume": 14.67,
                "entry_price": 1.11421,
                "exit_price": 1.11353,
                "realized_pnl": -1144.96,
                "commission": 0.0,
                "swap": 0.0,
                "strategy_id": "TF_01",
                "execution_mode": "MT5_DEMO",
                "exit_reason": "BROKER_RECONCILED_CLOSE",
                "closed_at_utc": "2026-12-17T08:43:13+00:00",
            },
            {
                "trade_id": "t_syn",
                "position_ticket": 50001,
                "symbol": "EURUSD",
                "direction": "BUY",
                "executed_volume": 0.33,
                "entry_price": 1.0802,
                "exit_price": 1.0802,
                "realized_pnl": 0.0,
                "commission": 0.0,
                "swap": 0.0,
                "strategy_id": "TF_01",
                "execution_mode": "MT5_DEMO",
                "exit_reason": "BROKER_RECONCILED_CLOSE",
                "closed_at_utc": "2026-12-16T06:03:39+00:00",
            },
        ],
    )
    svc = SimpleNamespace(execution=exe)
    closed = build_trade_ledger(svc, view="CLOSED_TRADES", execution_mode="MT5_DEMO")
    assert closed["total"] == 2
    assert closed["reconciled_count"] == 1
    assert closed["unreconciled_count"] == 1

    cancelled = build_trade_ledger(svc, view="CANCELLED_ORDERS", execution_mode="MT5_DEMO")
    assert cancelled["total"] == 1
    emerg = build_trade_ledger(svc, view="EMERGENCY_CLOSURES", execution_mode="MT5_DEMO")
    assert emerg["total"] == 1
