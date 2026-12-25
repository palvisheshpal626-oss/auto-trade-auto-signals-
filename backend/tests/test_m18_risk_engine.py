"""Automated verification suite for Phase 13: M18 Independent Risk Management Engine."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.intelligence.news_macro.models import EventImpactLevel
from app.main import create_app
from app.paper_trading.models import VirtualQuote
from app.risk.models import (
    KillSwitchActionRequest,
    RiskAccountSnapshot,
    RiskValidationRequest,
)
from app.strategies.models import SignalDirection, StrategyCategory, TradeIntent


def _valid_req(tag: str, **overrides: object) -> RiskValidationRequest:
    base = {
        "trade_intent_id": f"ti_{tag}_{uuid.uuid4().hex[:8]}",
        "symbol": "EURUSD",
        "asset_class": "FOREX",
        "timeframe": "H1",
        "direction": "BUY",
        "entry_price": 1.08012,
        "stop_loss": 1.07712,
        "take_profit": 1.08612,
        "strategy_id": "TF_01",
        "strategy_version": "1.0.0",
        "validation_status": "VALID",
        "data_quality": 1.0,
        "account_context": "PAPER",
        "bid": 1.08000,
        "ask": 1.08012,
        "quote_timestamp_utc": datetime.now(UTC).isoformat(),
        "expected_slippage_points": 2.0,
        "account_override": RiskAccountSnapshot(
            account_context="PAPER",
            account_id="virtual_default",
            currency="USD",
            balance=10_000.0,
            equity=10_000.0,
            free_margin=10_000.0,
            used_margin=0.0,
            leverage=100,
            open_positions=[],
        ),
    }
    base.update(overrides)
    return RiskValidationRequest(**base)  # type: ignore[arg-type]


def test_m18_all_25_rules_hmac_kill_switch_and_apis() -> None:
    app = create_app()
    with TestClient(app) as client:
        risk = client.app.state.services.risk_engine

        # Reset kill switch / drawdown cleanly for test
        risk.reset_kill_switch(KillSwitchActionRequest(scope="GLOBAL", confirm=True))
        risk.drawdown.daily_drawdown_pct = 0.0
        risk.drawdown.weekly_drawdown_pct = 0.0
        risk.drawdown.total_drawdown_pct = 0.0
        risk.drawdown.daily_trades_count = 0

        # 1. Valid TradeIntent passes all 25 rules & returns HMAC-signed ApprovedOrder
        ok_req = _valid_req("pass")
        res = risk.validate_trade_intent(ok_req)
        assert res.approved is True
        assert res.approved_order is not None
        assert len(res.rule_evaluations) == 25
        ao = res.approved_order

        # Verify HMAC token, mismatch rejection, and replay protection
        tampered = ao.model_copy(update={"approved_volume": 99.0})
        v_bad, msg_bad = risk.verify_approved_order(tampered, consume=False)
        assert v_bad is False
        assert "SIGNATURE" in msg_bad

        v_ok, _ = risk.verify_approved_order(
            ao, account_id="virtual_default", symbol="EURUSD", consume=True
        )
        assert v_ok is True
        v_replay, msg_rep = risk.verify_approved_order(ao, consume=True)
        assert v_replay is False
        assert "REPLAY" in msg_rep

        # 2. Duplicate idempotency key (R04)
        dup_res = risk.validate_trade_intent(ok_req)
        assert dup_res.approved is False
        assert dup_res.rejection is not None
        assert dup_res.rejection.blocking_rule_id == "R04"

        # 3. Missing equity fail-closed (R03)
        r03 = risk.validate_trade_intent(
            _valid_req(
                "r03",
                account_override=RiskAccountSnapshot(
                    balance=0.0, equity=0.0, free_margin=0.0, used_margin=0.0
                ),
            )
        )
        assert not r03.approved and r03.rejection.blocking_rule_id == "R03"

        # 4. Stale quote (R05) & wide spread (R06) & high slippage (R07)
        r05 = risk.validate_trade_intent(
            _valid_req(
                "r05",
                quote_timestamp_utc=(datetime.now(UTC) - timedelta(minutes=2)).isoformat(),
            )
        )
        assert not r05.approved and r05.rejection.blocking_rule_id == "R05"

        r06 = risk.validate_trade_intent(_valid_req("r06", bid=1.08000, ask=1.09000))
        assert not r06.approved and r06.rejection.blocking_rule_id == "R06"

        r07 = risk.validate_trade_intent(_valid_req("r07", expected_slippage_points=99.0))
        assert not r07.approved and r07.rejection.blocking_rule_id == "R07"

        # 5. Missing SL (R17), invalid TP (R18), low R:R (R19)
        r17 = risk.validate_trade_intent(_valid_req("r17", stop_loss=None))
        assert not r17.approved and r17.rejection.blocking_rule_id == "R17"

        r18 = risk.validate_trade_intent(_valid_req("r18", take_profit=1.07000))
        assert not r18.approved and r18.rejection.blocking_rule_id == "R18"

        r19 = risk.validate_trade_intent(_valid_req("r19", take_profit=1.08050))
        assert not r19.approved and r19.rejection.blocking_rule_id == "R19"

        # 6. News blackout (R09) via M10 EconomicCalendarEngine
        cal = client.app.state.services.news_macro.calendar
        cal.ingest_events(
            [
                {
                    "event_id": f"ev_nfp_{uuid.uuid4().hex[:6]}",
                    "event_name": "US Non-Farm Payrolls (NFP)",
                    "currency": "USD",
                    "impact_level": EventImpactLevel.HIGH.value,
                    "scheduled_at_utc": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
                }
            ]
        )
        r09 = risk.validate_trade_intent(_valid_req("r09"))
        assert not r09.approved and r09.rejection.blocking_rule_id == "R09"
        cal.events.clear()

        # 7. Correlated currency exposure cap (R23)
        r23 = risk.validate_trade_intent(
            _valid_req(
                "r23",
                account_override=RiskAccountSnapshot(
                    balance=10_000.0,
                    equity=10_000.0,
                    free_margin=6_000.0,
                    used_margin=4_000.0,
                    leverage=100,
                    open_positions=[
                        {
                            "symbol": "GBPUSD",
                            "direction": "BUY",
                            "volume": 3.5,
                            "entry_price": 1.25,
                            "contract_size": 100_000.0,
                        }
                    ],
                ),
            )
        )
        assert not r23.approved and r23.rejection.blocking_rule_id in ("R22", "R23")

        # 8. Kill switch activation latency < 100 ms & blocks new TradeIntents (R01)
        ks_res = client.post(
            "/api/v1/risk/kill-switch/activate",
            json={"scope": "GLOBAL", "reason": "Latency & firewall test"},
        )
        assert ks_res.status_code == 200
        assert ks_res.json()["latency_ms"] < 100.0

        r01 = risk.validate_trade_intent(_valid_req("r01"))
        assert not r01.approved and r01.rejection.blocking_rule_id == "R01"

        # Reset requires confirm=True
        assert (
            client.post(
                "/api/v1/risk/kill-switch/reset", json={"scope": "GLOBAL", "confirm": False}
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/v1/risk/kill-switch/reset", json={"scope": "GLOBAL", "confirm": True}
            ).status_code
            == 200
        )

        # 9. M14 -> M18 -> M17 Paper Trading integration (unprotected intent blocked)
        paper = client.app.state.services.paper_trading
        q = VirtualQuote(
            symbol="EURUSD",
            bid=1.08000,
            ask=1.08012,
            timestamp_utc=datetime.now(UTC).isoformat(),
            source="TEST_QUOTE",
        )
        bad_intent = TradeIntent(
            intent_id=f"bad_ti_{uuid.uuid4().hex[:6]}",
            symbol="EURUSD",
            asset_class="FOREX",
            timeframe="H1",
            direction=SignalDirection.BUY,
            strategy_ids=["TF_01"],
            strategy_versions={"TF_01": "1.0.0"},
            strategy_categories=[StrategyCategory.TREND_FOLLOWING],
            entry_reference=1.08012,
            stop_loss_reference=None,  # Missing SL -> blocked by M18 R17!
            take_profit_reference=1.08612,
            weighted_buy_score=0.9,
            weighted_sell_score=0.05,
            weighted_hold_score=0.05,
            regime="STRONG_UPTREND",
            regime_probability=0.9,
            timeframe_confluence=0.9,
            signal_timestamp_utc=datetime.now(UTC),
            data_timestamp_utc=datetime.now(UTC),
            expiration_timestamp_utc=datetime.now(UTC) + timedelta(hours=1),
            validation_status="VALID",
            data_quality=1.0,
            decision_explanation="Missing SL test",
        )
        assert paper.execute_trade_intent(bad_intent, quote_override=q) is None

        # 10. Verify all /api/v1/risk/* endpoints
        assert client.get("/api/v1/risk/overview").status_code == 200
        assert client.get("/api/v1/risk/settings").status_code == 200
        assert client.get("/api/v1/risk/rules").status_code == 200
        assert client.get("/api/v1/risk/rules/R01").status_code == 200
        assert client.get("/api/v1/risk/approvals").status_code == 200
        assert client.get("/api/v1/risk/rejections").status_code == 200
        assert client.get("/api/v1/risk/exposure").status_code == 200
        assert client.get("/api/v1/risk/drawdown").status_code == 200
        assert client.get("/api/v1/risk/positions").status_code == 200
        assert client.get("/api/v1/risk/kill-switch").status_code == 200
        assert client.get("/api/v1/risk/news-lockouts").status_code == 200
        assert client.get("/api/v1/risk/audit").status_code == 200
        assert client.get("/api/v1/risk/health").status_code == 200
