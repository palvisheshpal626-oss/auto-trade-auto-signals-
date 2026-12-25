"""Deterministic Phase 39 tests: authorization, LIVE rejection, preflight, small-account matrix, pilot tagging."""

from __future__ import annotations

from app.core.qualified_demo_campaign_engine import (
    DEMO_CAMPAIGN_VERSION,
    SAFETY_LOCK,
    compute_config_hash,
    evaluate_demo_preflight,
    evaluate_small_account_matrix,
    format_moti_campaign_summary,
    tag_order_purpose,
    verify_campaign_authorization,
)


def test_authorization_and_live_rejection():
    assert verify_campaign_authorization(None)["authorized"] is False
    live_try = {
        "environment": "LIVE",
        "operator_approved": True,
        "account_identity": "acct-real",
        "expires_at_utc": "2099-01-01T00:00:00+00:00",
    }
    res_live = verify_campaign_authorization(live_try, now_utc_iso="2026-12-25T12:00:00+00:00")
    assert res_live["authorized"] is False
    assert "NON_DEMO_ENVIRONMENT_BLOCKED" in res_live["reasons"]

    exp_try = {
        "environment": "DEMO",
        "operator_approved": True,
        "account_identity": "demo-123",
        "expires_at_utc": "2020-01-01T00:00:00+00:00",
    }
    assert "AUTHORIZATION_EXPIRED" in verify_campaign_authorization(exp_try, now_utc_iso="2026-12-25T12:00:00+00:00")["reasons"]

    ok_try = {
        "environment": "DEMO",
        "operator_approved": True,
        "account_identity": "demo-123",
        "expires_at_utc": "2027-01-01T00:00:00+00:00",
    }
    assert verify_campaign_authorization(ok_try, now_utc_iso="2026-12-25T12:00:00+00:00")["authorized"] is True


def test_preflight_small_account_pilot_tag_and_moti():
    pf_bad = evaluate_demo_preflight(False, False, False, False, True, True, False, 1.50)
    assert pf_bad["preflight_passed"] is False
    assert pf_bad["recommended_mode"] == "SHADOW_VALIDATION"
    assert pf_bad["execution_allowed"] is False
    assert "DEMO_AUTHORIZATION_REQUIRED" in pf_bad["blockers"]
    assert "WAITING_FOR_ELIGIBLE_STRATEGY" in pf_bad["blockers"]

    pf_ok = evaluate_demo_preflight(True, True, True, True, True, True, False, 1.85)
    assert pf_ok["preflight_passed"] is True
    assert pf_ok["execution_allowed"] is False  # engine itself never executes

    mat = evaluate_small_account_matrix([10, 50, 500, 1000], risk_pct=0.25, stop_pct=0.015, min_notional_usd=100.0)
    by_bal = {r["balance_usdt"]: r["status"] for r in mat}
    assert by_bal[10] == "ACCOUNT_CAPITAL_INSUFFICIENT"
    assert by_bal[50] == "ACCOUNT_CAPITAL_INSUFFICIENT"
    assert by_bal[500] == "ACCOUNT_CAPITAL_INSUFFICIENT"  # $1.25 / 0.015 = $83.33 < $100
    assert by_bal[1000] == "FEASIBLE"

    tp = tag_order_purpose(is_technical_pilot=True)
    assert tp["tag"] == "DEMO_TECHNICAL_PILOT" and tp["include_in_strategy_metrics"] is False
    st = tag_order_purpose(is_technical_pilot=False)
    assert st["tag"] == "DEMO_QUALIFIED_STRATEGY" and st["include_in_strategy_metrics"] is True

    h1 = compute_config_hash({"a": 1, "b": 2})
    h2 = compute_config_hash({"b": 2, "a": 1})
    assert h1 == h2

    msg = format_moti_campaign_summary({"primary_blockers": ["DEMO_AUTHORIZATION_REQUIRED"], "min_feasible_pilot_balance_usdt": 600})
    assert msg.startswith("Hi Vishesh!")
    assert "No DEMO or LIVE order was placed" in msg
    assert DEMO_CAMPAIGN_VERSION.startswith("cf-demo-campaign-v39")
    assert SAFETY_LOCK["live_trading_enabled"] is False
