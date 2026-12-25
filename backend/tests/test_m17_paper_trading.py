"""Automated verification suite for Phase 12: M17 Paper Trading Engine."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.paper_trading.models import (
    PaperTradingMode,
    VirtualOrderRequest,
    VirtualOrderStatus,
    VirtualOrderType,
    VirtualPositionStatus,
    VirtualQuote,
)
from app.strategies.models import SignalDirection, StrategyCategory, TradeIntent


def test_m17_strict_isolation_from_mt5_order_send() -> None:
    """Safety: M17 must never import or call MT5 order_send()."""
    paper_dir = Path(__file__).resolve().parents[1] / "app" / "paper_trading"
    for py_file in paper_dir.glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        assert "order_send(" not in src, f"Forbidden order_send() call in {py_file}"


def test_m17_virtual_broker_execution_sl_tp_trailing_partial_and_recovery() -> None:
    app = create_app()
    with TestClient(app) as client:
        paper = client.app.state.services.paper_trading
        now_iso = datetime.now(UTC).isoformat()
        live_q = VirtualQuote(
            symbol="EURUSD",
            bid=1.08000,
            ask=1.08012,
            timestamp_utc=now_iso,
            source="TEST_QUOTE",
            is_stale=False,
        )
        # Clean up any leftover open positions from prior runs so R16 starts clean
        for pid in list(paper.broker.positions):
            paper.close_position(pid, quote_override=live_q)

        # 1. Stale quote rejected
        stale_q = VirtualQuote(
            symbol="EURUSD",
            bid=1.08000,
            ask=1.08012,
            timestamp_utc=(datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
            source="MT5_LIVE",
            is_stale=True,
        )
        rej = paper.submit_order(
            VirtualOrderRequest(
                symbol="EURUSD",
                order_type=VirtualOrderType.MARKET_BUY,
                direction="BUY",
                volume=0.1,
                quote_override=stale_q,
            )
        )
        assert rej.status == VirtualOrderStatus.REJECTED

        # 2. Missing quote rejected (when MT5 disconnected)
        miss = paper.submit_order(
            VirtualOrderRequest(
                symbol="ZZZZZZ",
                order_type=VirtualOrderType.MARKET_BUY,
                direction="BUY",
                volume=0.1,
            )
        )
        assert miss.status == VirtualOrderStatus.REJECTED

        # 3. Market BUY executes at Ask + slippage, with idempotency dedup
        run_tag = uuid.uuid4().hex[:8]
        o1 = paper.submit_order(
            VirtualOrderRequest(
                symbol="EURUSD",
                order_type=VirtualOrderType.MARKET_BUY,
                direction="BUY",
                volume=0.20,
                stop_loss=1.07700,
                take_profit=1.08600,
                trailing_stop_pips=20.0,
                break_even_trigger_pips=15.0,
                idempotency_key=f"dedup_key_{run_tag}",
                strategy_id="TF_01",
                quote_override=live_q,
            )
        )
        o1_dup = paper.submit_order(
            VirtualOrderRequest(
                symbol="EURUSD",
                order_type=VirtualOrderType.MARKET_BUY,
                direction="BUY",
                volume=0.20,
                idempotency_key=f"dedup_key_{run_tag}",
                quote_override=live_q,
            )
        )
        assert o1.status == VirtualOrderStatus.FILLED
        assert o1.order_id == o1_dup.order_id
        assert o1.simulated_fill_price is not None
        assert o1.simulated_fill_price >= live_q.ask
        pos_id = o1.related_position_id
        assert pos_id is not None

        # 4. Break-even + Trailing stop + Partial close (50%)
        up_q = VirtualQuote(
            symbol="EURUSD",
            bid=1.08250,
            ask=1.08262,
            timestamp_utc=now_iso,
            source="TEST_QUOTE",
        )
        paper.broker.process_quote_update(up_q)
        pos = paper.broker.positions[pos_id]
        assert pos.break_even_moved is True
        assert pos.stop_loss is not None and pos.stop_loss >= pos.entry_price

        tr_part = paper.close_position(pos_id, fraction=0.5, quote_override=up_q)
        assert tr_part is not None
        assert pos.status == VirtualPositionStatus.PARTIALLY_CLOSED
        assert pos.volume == 0.10

        # 5. Gap-beyond-SL realistic exit (fills at gapped Bid, not exact SL)
        gap_q = VirtualQuote(
            symbol="EURUSD",
            bid=1.07500,
            ask=1.07512,
            timestamp_utc=now_iso,
            source="TEST_QUOTE",
        )
        closed = paper.broker.process_quote_update(gap_q)
        assert len(closed) == 1
        assert closed[0].exit_reason == "SL"
        assert closed[0].exit_price <= gap_q.bid

        # 6. Pending order + cancel
        pend = paper.submit_order(
            VirtualOrderRequest(
                symbol="EURUSD",
                order_type=VirtualOrderType.BUY_LIMIT,
                direction="BUY",
                volume=0.10,
                requested_price=1.07000,
                quote_override=live_q,
            )
        )
        assert pend.status == VirtualOrderStatus.PENDING
        cancel_res = client.post(f"/api/v1/paper/orders/{pend.order_id}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == VirtualOrderStatus.CANCELLED.value

        # 7. M14 TradeIntent consumption
        intent = TradeIntent(
            intent_id=f"intent_m17_{run_tag}",
            symbol="EURUSD",
            asset_class="FOREX",
            timeframe="H1",
            direction=SignalDirection.SELL,
            strategy_ids=["TF_01"],
            strategy_versions={"TF_01": "1.0.0"},
            strategy_categories=[StrategyCategory.TREND_FOLLOWING],
            entry_reference=1.0800,
            stop_loss_reference=1.0830,
            take_profit_reference=1.0500,
            weighted_buy_score=0.1,
            weighted_sell_score=0.8,
            weighted_hold_score=0.1,
            regime="STRONG_DOWNTREND",
            regime_probability=0.85,
            timeframe_confluence=0.8,
            signal_timestamp_utc=datetime.now(UTC),
            data_timestamp_utc=datetime.now(UTC),
            expiration_timestamp_utc=datetime.now(UTC) + timedelta(hours=1),
            validation_status="VALID",
            data_quality=1.0,
            decision_explanation="Test intent",
        )
        i_ord = paper.execute_trade_intent(intent, quote_override=live_q)
        assert i_ord is not None
        assert i_ord.status == VirtualOrderStatus.FILLED

        # 8. Control center & REST endpoints
        assert client.get("/api/v1/paper/overview").status_code == 200
        assert client.get("/api/v1/paper/account").status_code == 200
        assert client.get("/api/v1/paper/settings").status_code == 200
        assert client.get("/api/v1/paper/orders").status_code == 200
        assert client.get("/api/v1/paper/positions").status_code == 200
        assert client.get("/api/v1/paper/trades").status_code == 200
        assert client.get("/api/v1/paper/analytics").status_code == 200
        assert client.get("/api/v1/paper/equity-curve").status_code == 200
        assert client.get("/api/v1/paper/leaderboard?source=COMBINED").status_code == 200
        assert client.get("/api/v1/paper/strategies").status_code == 200
        assert client.get("/api/v1/paper/execution-settings").status_code == 200
        assert client.get("/api/v1/paper/logs").status_code == 200
        conn_st = client.get("/api/v1/paper/connection-status")
        assert conn_st.status_code == 200
        assert conn_st.json()["live_trading_enabled"] is False
        assert conn_st.json()["mt5_order_send_isolated"] is True

        # Reset without confirm=True must fail
        bad_reset = client.post("/api/v1/paper/reset", json={"confirm": False})
        assert bad_reset.status_code == 400

        assert (
            client.post(
                "/api/v1/paper/start", json={"mode": PaperTradingMode.MANUAL.value}
            ).status_code
            == 200
        )
        assert client.post("/api/v1/paper/pause").status_code == 200
        assert client.post("/api/v1/paper/resume").status_code == 200
        assert client.post("/api/v1/paper/stop").status_code == 200

    # 9. Restart recovery check: new app instance restores persisted positions/trades/account
    app2 = create_app()
    with TestClient(app2) as client2:
        trades2 = client2.get("/api/v1/paper/trades").json()
        assert len(trades2) >= 2
        pos2 = client2.get("/api/v1/paper/positions").json()
        assert len(pos2) >= 1
