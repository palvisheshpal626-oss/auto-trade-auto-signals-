"""Tests for complete isolated live paper-trading lifecycle (Section 04)."""

from __future__ import annotations

from app.core.live_paper_lifecycle import PaperPositionLifecycle


def test_full_paper_lifecycle_happy_path_and_isolation() -> None:
    pos = PaperPositionLifecycle(
        position_id="pp-1",
        campaign_id="C01",
        symbol="ETHUSDT",
        direction="LONG",
        quantity=0.05,
        initial_risk_usdt=1.0,
        fees_usdt=0.08,
        funding_usdt=0.02,
        slippage_usdt=0.02,
    )
    assert pos.transition("RESEARCH_QUALIFICATION")["ok"] is True
    assert pos.transition("ENTRY_PENDING")["ok"] is True
    assert pos.transition("ENTRY_FILLED")["ok"] is True
    pos.entry_price = 1560.0
    assert pos.transition("POSITION_OPEN")["ok"] is True
    assert pos.transition("EXIT_TRIGGERED")["ok"] is True
    pos.exit_price = 1600.0
    pos.exit_reason = "TP1"
    assert pos.transition("POSITION_CLOSED")["ok"] is True
    assert pos.transition("ECONOMIC_SETTLEMENT")["ok"] is True

    stl = pos.settle()
    # gross = (1600 - 1560) * 0.05 = 2.00; costs = 0.12; net = 1.88
    assert stl["settled"] is True
    assert stl["gross_pnl_usdt"] == 2.0
    assert stl["total_costs_usdt"] == 0.12
    assert stl["net_pnl_usdt"] == 1.88
    assert stl["net_r"] == 1.88
    assert stl["economic_outcome"] == "WIN"
    assert stl["broker_pnl_delta"] == 0.0

    # Exactly-once learning reconciliation
    assert pos.reconcile_learning_once()["processed"] is True
    assert pos.reconcile_learning_once()["processed"] is False


def test_invalid_transition_and_expired_entry() -> None:
    pos = PaperPositionLifecycle(
        position_id="pp-2",
        campaign_id="C02",
        symbol="ETHUSDT",
        direction="LONG",
        quantity=0.05,
    )
    # Cannot jump directly to POSITION_CLOSED from PREDICTION
    assert pos.transition("POSITION_CLOSED")["ok"] is False
    assert pos.transition("RESEARCH_QUALIFICATION")["ok"] is True
    assert pos.transition("ENTRY_PENDING")["ok"] is True
    assert pos.transition("EXPIRED")["ok"] is True
    assert pos.state == "EXPIRED"
    assert pos.settle()["economic_outcome"] == "UNRESOLVED"
