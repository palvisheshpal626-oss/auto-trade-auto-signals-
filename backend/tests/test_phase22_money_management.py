"""Deterministic unit tests for Phase 22 Advanced Money Management Engine."""

from __future__ import annotations

from decimal import Decimal

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.capital_routes import router
from app.core.money_management_engine import (
    MONEY_MGMT_VERSION,
    SAFETY_LOCK,
    SizingPreviewRequest,
    build_moti_money_summary,
    calculate_personalized_sizing,
    compute_drawdown_throttle,
    evaluate_win_rate_milestones,
    monte_carlo_capital_survival,
)


def _req(**overrides):
    base = dict(
        balance=Decimal("1000"),
        equity=Decimal("1000"),
        available_margin=Decimal("1000"),
        risk_per_trade_pct=Decimal("1"),
        symbol="BTCUSDT",
        venue="BINANCE_FUTURES",
        direction="LONG",
        entry_price=Decimal("90000"),
        stop_loss=Decimal("89000"),
        take_profit_1=Decimal("92200"),
        take_profit_2=Decimal("93000"),
        take_profit_3=Decimal("94000"),
        step_size=Decimal("0.001"),
        min_qty=Decimal("0.001"),
        max_qty=Decimal("1000"),
        min_notional=Decimal("50"),
        max_leverage=5,
    )
    base.update(overrides)
    return SizingPreviewRequest(**base)


def test_safety_lock_and_small_account_insufficient_capital() -> None:
    assert MONEY_MGMT_VERSION == "cf-money-management-v22.0.0"
    assert SAFETY_LOCK["shadow_mode"] is True
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["min_reward_risk"] == 1.80

    for bal in ("10", "25", "50", "100"):
        res = calculate_personalized_sizing(_req(balance=Decimal(bal), equity=Decimal(bal), available_margin=Decimal(bal)))
        assert res["qualification_status"] == "INSUFFICIENT_CAPITAL"
        assert res["quantity"] == "0.00000000"
        assert res["execution_allowed"] is False
        assert "INSUFFICIENT_CAPITAL" in res["rejection_reasons"]

    ok = calculate_personalized_sizing(_req(balance=Decimal("1000"), equity=Decimal("1000"), available_margin=Decimal("1000")))
    assert ok["qualification_status"] == "PLANNING_ONLY_SIZED"
    assert Decimal(ok["estimated_loss_at_sl"]) <= Decimal("10")
    assert ok["execution_allowed"] is False
    assert ok["calibrated_win_probability"] is None
    # Partial TP reconciliation equals total qty
    tp_sum = Decimal(ok["tp_quantities"]["tp1"]) + Decimal(ok["tp_quantities"]["tp2"]) + Decimal(ok["tp_quantities"]["tp3"])
    assert tp_sum == Decimal(ok["quantity"])


def test_geometry_exhausted_budgets_throttle_and_rr_gate() -> None:
    assert "INVALID_LONG_STOP_GE_ENTRY" in calculate_personalized_sizing(_req(stop_loss=Decimal("91000")))["rejection_reasons"]
    assert "INVALID_SHORT_STOP_LE_ENTRY" in calculate_personalized_sizing(_req(direction="SHORT", stop_loss=Decimal("88000"), take_profit_1=Decimal("85000")))["rejection_reasons"]
    assert "ZERO_OR_NEGATIVE_EQUITY" in calculate_personalized_sizing(_req(equity=Decimal("0"), available_margin=Decimal("0")))["rejection_reasons"]
    assert "DAILY_RISK_EXHAUSTED" in calculate_personalized_sizing(_req(remaining_daily_risk_usd=Decimal("0")))["rejection_reasons"]
    assert "WEEKLY_RISK_EXHAUSTED" in calculate_personalized_sizing(_req(remaining_weekly_risk_usd=Decimal("0")))["rejection_reasons"]
    assert "PORTFOLIO_RISK_EXHAUSTED" in calculate_personalized_sizing(_req(remaining_portfolio_risk_usd=Decimal("0")))["rejection_reasons"]
    assert any(r.startswith("NET_RR_BELOW_MIN") for r in calculate_personalized_sizing(_req(take_profit_1=Decimal("90500"), take_profit_2=Decimal("90500"), take_profit_3=Decimal("90500")))["rejection_reasons"])

    assert compute_drawdown_throttle(Decimal("2")) == Decimal("1.00")
    assert compute_drawdown_throttle(Decimal("6")) == Decimal("0.50")
    assert compute_drawdown_throttle(Decimal("12")) == Decimal("0.25")
    assert compute_drawdown_throttle(Decimal("25")) == Decimal("0")


def test_milestones_mc_api_and_moti() -> None:
    ms = evaluate_win_rate_milestones(resolved_trades=187, wins=88, losses=99, expectancy_r=0.1679, cost_2x_expectancy_r=None)
    assert len(ms) == 4
    assert all(m["status"] == "TARGET_NOT_ACHIEVED" for m in ms)

    mc = monte_carlo_capital_survival([-1.0, 2.0, -1.0, 1.8, -1.0, 2.2, -1.0, -1.0, 2.0, -1.0, 1.9, -1.0], initial_capital=1000.0, risk_per_trade_pct=0.5, iterations=100)
    assert mc["status"] == "COMPLETED"
    assert mc["terminal_p05"] <= mc["terminal_p50"] <= mc["terminal_p95"]

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    r = client.post("/api/v1/capital/size-preview", json={
        "balance": "100", "equity": "100", "available_margin": "100",
        "risk_per_trade_pct": "1", "symbol": "BTCUSDT", "venue": "BINANCE_FUTURES",
        "direction": "LONG", "entry_price": "90000", "stop_loss": "89000", "take_profit_1": "92200",
    })
    assert r.status_code == 200
    assert r.json()["qualification_status"] == "INSUFFICIENT_CAPITAL"
    assert r.json()["execution_allowed"] is False

    moti = build_moti_money_summary(sizing=r.json(), resolved_trades=187, win_rate_pct=47.06)
    assert moti.startswith("Hi Vishesh!")
    assert "insufficient" in moti
    assert "configured risk limit" in moti
