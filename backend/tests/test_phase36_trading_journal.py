"""Deterministic Phase 36 tests: Decimal P&L fixtures, partial exits, reconciliation, audit trail, safety."""

from __future__ import annotations

import sqlite3

import pytest

from app.core.trading_journal_engine import (
    SAFETY_LOCK,
    TRADING_JOURNAL_VERSION,
    append_trade_correction,
    apply_trade_exit,
    calculate_linear_pnl,
    calculate_r_multiple,
    classify_trade_mistake,
    create_manual_account,
    format_moti_journal_summary,
    reconcile_account_balance,
    record_manual_trade,
    sanitize_csv_cell,
)


def test_section82_decimal_accounting_fixtures():
    # Fixture 1: Linear BTCUSDT LONG, 90k -> 91k, qty 0.005, costs 0.50 -> net 4.50
    f1 = calculate_linear_pnl("LONG", "90000", "91000", "0.005", "0.50")
    assert f1 == {"gross_pnl": "5.0000", "total_costs": "0.5000", "net_pnl": "4.5000"}

    # Fixture 2: Linear BTCUSDT SHORT, 90k -> 91k, qty 0.005, costs 0.50 -> net -5.50
    f2 = calculate_linear_pnl("SHORT", "90000", "91000", "0.005", "0.50")
    assert f2 == {"gross_pnl": "-5.0000", "total_costs": "0.5000", "net_pnl": "-5.5000"}

    # Fixture 3: 500 + 100 deposit + 20 trading profit - 50 withdrawal = 570
    f3 = reconcile_account_balance("500", "100", "50", "20", reported_ending_balance="570")
    assert f3["expected_ending_balance"] == "570.0000"
    assert f3["net_trading_pnl"] == "20.0000"
    assert f3["reconciliation_difference"] == "0.0000"

    assert calculate_r_multiple("4.50", "2.25") == "2.0000"
    assert calculate_r_multiple("4.50", "0") is None
    assert calculate_r_multiple("4.50", None) is None

    with pytest.raises(ValueError):
        calculate_linear_pnl("LONG", "-1", "91000", "0.005")


def test_manual_account_partial_exits_corrections_and_sanitization():
    conn = sqlite3.connect(":memory:")
    acct = create_manual_account(conn, "Vishesh Manual Test", "MANUAL_REAL_ACCOUNT", "BINANCE_FUTURES", "USDT", "500")
    assert acct["verification_status"] == "MANUAL_UNVERIFIED"
    assert acct["execution_allowed"] is False

    trd = record_manual_trade(
        conn, acct["account_id"], "MANUAL_REAL_ACCOUNT", "BINANCE_FUTURES",
        "BTCUSDT", "LONG", "90000", "0.010", initial_risk_amount="10",
        has_causal_feature_snapshot=False, notes="isolated test",
    )
    assert trd["learning_eligibility"] == "BEHAVIOR_ANALYSIS_ONLY"
    assert trd["execution_allowed"] is False

    # Partial exit 0.005 @ 91000, cost 0.50 -> net 4.50, PARTIALLY_CLOSED
    p1 = apply_trade_exit(conn, trd["trade_id"], "91000", "0.005", "0.50")
    assert p1["status"] == "PARTIALLY_CLOSED"
    assert p1["remaining_qty"] == "0.005"
    assert p1["net_pnl"] == "4.5000"

    # Over-closure blocked
    with pytest.raises(ValueError):
        apply_trade_exit(conn, trd["trade_id"], "91500", "0.010", "0.50")

    # Final exit 0.005 @ 92000, cost 0.50 -> leg gross 10, leg net 9.50 -> total net 14.00
    p2 = apply_trade_exit(conn, trd["trade_id"], "92000", "0.005", "0.50")
    assert p2["status"] == "CLOSED"
    assert p2["net_pnl"] == "14.0000"
    assert p2["r_multiple"] == "1.4000"
    assert p2["economic_outcome"] == "WIN"

    cor = append_trade_correction(conn, trd["trade_id"], "notes", "isolated test", "updated note", "typo fix")
    assert cor["correction_id"].startswith("cor-")
    conn.close()

    assert sanitize_csv_cell("=CMD|' /C calc'!A0").startswith("'")
    assert sanitize_csv_cell("BTCUSDT") == "BTCUSDT"
    assert classify_trade_mistake(stop_widened=True) == "VERIFIED_RULE_VIOLATION"
    assert classify_trade_mistake(is_loss=True) == "NORMAL_STRATEGY_LOSS"

    msg = format_moti_journal_summary({"mt5_synced_deals": 27, "m19_trades": 16, "m17_trades": 32})
    assert msg.startswith("Hi Vishesh!")
    assert "AUTHENTICATION_REQUIRED" in msg
    assert TRADING_JOURNAL_VERSION.startswith("cf-trading-journal-v36")
    assert SAFETY_LOCK["live_trading_enabled"] is False
