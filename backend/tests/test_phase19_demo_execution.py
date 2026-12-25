"""Deterministic unit tests for Phase 19 DEMO Execution Verification Engine."""

from __future__ import annotations

import sqlite3

from app.crypto_futures.demo_execution_verifier import (
    DEMO_VERIFIER_VERSION,
    SAFETY_LOCK,
    AuthorizationToken,
    build_moti_account_summary,
    calculate_binance_safe_quantity,
    classify_execution_error,
    compute_economic_breakeven,
    ensure_demo_schema,
    redact_secret,
    reserve_risk_atomic,
    route_execution_request,
    validate_authorization_token,
    validate_state_transition,
    validate_trailing_stop_update,
)


def test_safety_lock_routing_and_live_blocking() -> None:
    assert DEMO_VERIFIER_VERSION == "cf-demo-execution-verifier-v19.0.0"
    assert SAFETY_LOCK["live_trading_enabled"] is False
    assert SAFETY_LOCK["real_trading_authorized"] is False
    assert SAFETY_LOCK["auto_promotion_applied"] is False
    assert SAFETY_LOCK["min_reward_risk"] == 1.80
    assert SAFETY_LOCK["real_account_verdict"] == "NOT_READY_FOR_LIVE"

    # LIVE strictly blocked
    assert route_execution_request(provider="binance", environment="BINANCE_LIVE", symbol="BTCUSDT", direction="BUY", execution_capability="LIVE")["allowed"] is False
    assert route_execution_request(provider="mt5", environment="MT5_LIVE", symbol="EURUSD", direction="SELL", execution_capability="DEMO")["allowed"] is False
    # Cross-provider strictly blocked
    assert route_execution_request(provider="binance", environment="MT5_DEMO", symbol="BTCUSDT", direction="BUY", execution_capability="DEMO")["status"] == "CROSS_PROVIDER_BLOCKED"
    assert route_execution_request(provider="mt5", environment="BINANCE_FUTURES_DEMO", symbol="EURUSD", direction="BUY", execution_capability="DEMO")["status"] == "CROSS_PROVIDER_BLOCKED"
    # Proper routing
    assert route_execution_request(provider="binance", environment="BINANCE_FUTURES_DEMO", symbol="BTCUSDT", direction="BUY", execution_capability="DEMO")["adapter"] == "BINANCE_FUTURES_DEMO_ADAPTER"
    assert route_execution_request(provider="mt5", environment="MT5_DEMO", symbol="EURUSD", direction="SELL", execution_capability="DEMO")["adapter"] == "MT5_DEMO_ADAPTER"
    assert route_execution_request(provider="binance", environment="BINANCE_FUTURES_DEMO", symbol="BTCUSDT", direction="WAIT", execution_capability="DEMO")["status"] == "NO_ORDER_WAIT"
    assert route_execution_request(provider="binance", environment="BINANCE_FUTURES_DEMO", symbol="BTCUSDT", direction="BUY", execution_capability="DATA_ONLY")["status"] == "DATA_ONLY_BLOCKED"


def test_authorization_token_and_state_machine() -> None:
    assert validate_authorization_token(None, account_identifier="acc1", environment="MT5_DEMO", symbol="EURUSD", risk_budget=10.0)["status"] == "DEMO_ORDER_AUTHORIZATION_REQUIRED"

    tok = AuthorizationToken(
        authorization_id="auth-1",
        account_identifier="mt5-demo-3829",
        environment="MT5_DEMO",
        allowed_symbols=("EURUSD",),
        max_risk_budget=50.0,
        expires_at_utc="2027-01-01T00:00:00+00:00",
        operator_reference="op-ref",
    )
    assert validate_authorization_token(tok, account_identifier="mt5-demo-3829", environment="MT5_DEMO", symbol="EURUSD", risk_budget=25.0, now_utc="2026-12-25T05:00:00+00:00")["authorized"] is True
    assert validate_authorization_token(tok, account_identifier="wrong", environment="MT5_DEMO", symbol="EURUSD", risk_budget=25.0, now_utc="2026-12-25T05:00:00+00:00")["status"] == "ACCOUNT_MISMATCH"
    assert validate_authorization_token(tok, account_identifier="mt5-demo-3829", environment="MT5_DEMO", symbol="XAUUSD", risk_budget=25.0, now_utc="2026-12-25T05:00:00+00:00")["status"] == "SYMBOL_NOT_AUTHORIZED"
    assert validate_authorization_token(tok, account_identifier="mt5-demo-3829", environment="MT5_DEMO", symbol="EURUSD", risk_budget=100.0, now_utc="2026-12-25T05:00:00+00:00")["status"] == "RISK_BUDGET_EXCEEDED"
    assert validate_authorization_token(tok, account_identifier="mt5-demo-3829", environment="MT5_DEMO", symbol="EURUSD", risk_budget=10.0, now_utc="2028-01-01T00:00:00+00:00")["status"] == "AUTHORIZATION_EXPIRED"

    assert validate_state_transition("CREATED", "PREFLIGHT_PENDING")["valid"] is True
    assert validate_state_transition("FILLED", "PROTECTION_PENDING")["valid"] is True
    assert validate_state_transition("SETTLED", "OPEN")["valid"] is False
    assert validate_state_transition("SUBMISSION_PENDING", "UNKNOWN")["valid"] is True
    assert validate_state_transition("UNKNOWN", "RECONCILIATION_REQUIRED")["valid"] is True


def test_sizing_atomic_reservation_errors_trailing_and_moti() -> None:
    # Conservative Binance sizing
    ok = calculate_binance_safe_quantity(
        entry_price=90000.0, stop_loss=89000.0, approved_risk_usd=100.0,
        step_size=0.001, min_qty=0.001, max_qty=100.0, min_notional=50.0,
    )
    assert ok["approved"] is True
    assert ok["quantity"] > 0
    assert ok["estimated_loss_usd"] <= 100.0

    too_small = calculate_binance_safe_quantity(
        entry_price=90000.0, stop_loss=85000.0, approved_risk_usd=1.0,
        step_size=0.001, min_qty=0.001, max_qty=100.0, min_notional=50.0,
    )
    assert too_small["approved"] is False
    assert "MIN_QTY_EXCEEDS_RISK" in too_small["reason"]

    # Atomic risk reservation
    conn = sqlite3.connect(":memory:")
    ensure_demo_schema(conn)
    r1 = reserve_risk_atomic(conn, execution_request_id="req-1", account_identifier="acc-1", requested_risk=60.0, requested_margin=200.0, max_open_risk=100.0, available_margin=500.0)
    assert r1["reserved"] is True
    r2 = reserve_risk_atomic(conn, execution_request_id="req-2", account_identifier="acc-1", requested_risk=60.0, requested_margin=200.0, max_open_risk=100.0, available_margin=500.0)
    assert r2["reserved"] is False
    assert "OPEN_RISK_CAP_EXCEEDED" in r2["reason"]
    r_dup = reserve_risk_atomic(conn, execution_request_id="req-1", account_identifier="acc-1", requested_risk=10.0, requested_margin=10.0, max_open_risk=100.0, available_margin=500.0)
    assert r_dup["reserved"] is False and r_dup.get("duplicate") is True
    conn.close()

    assert classify_execution_error("TIMEOUT")["retryable"] is False
    assert classify_execution_error("TIMEOUT")["action"] == "RECONCILE_FIRST_DO_NOT_RESUBMIT"
    assert classify_execution_error("RATE_LIMIT")["retryable"] is True
    assert classify_execution_error("AUTHENTICATION")["retryable"] is False

    assert validate_trailing_stop_update("LONG", 100.0, 102.0) is True
    assert validate_trailing_stop_update("LONG", 100.0, 99.0) is False
    assert validate_trailing_stop_update("SHORT", 100.0, 98.0) is True
    assert validate_trailing_stop_update("SHORT", 100.0, 101.0) is False

    assert compute_economic_breakeven("LONG", 100.0, fee_bps_rt=10.0, funding_bps=2.0) > 100.0
    assert compute_economic_breakeven("SHORT", 100.0, fee_bps_rt=10.0, funding_bps=2.0) < 100.0
    assert redact_secret("supersecret1234") == "***1234"
    assert redact_secret(None) == "<NOT_SET>"

    moti = build_moti_account_summary(
        mt5_connected=True, mt5_balance=96033.43, mt5_currency="USD", mt5_open_positions=0,
        binance_demo_authenticated=False, phase18_status="WAITING_FOR_ELIGIBLE_CHALLENGER",
    )
    assert moti.startswith("Hi Vishesh!")
    assert "96033.43 USD" in moti
    assert "LIVE trading remains strictly disabled" in moti
