"""Automated verification suite for Phase 14: M19 MT5 Execution Engine."""

from __future__ import annotations

import types
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient

from app.execution.models import ExecutionMode, ExecutionOrderStatus
from app.main import create_app
from app.risk.models import KillSwitchActionRequest, RiskAccountSnapshot, RiskValidationRequest


def _make_demo_mt5_mocks(
    *,
    fill_price: float = 1.08020,
    with_initial_sl: bool = True,
    sl_modify_succeeds: bool = True,
    trade_mode: int = 0,  # 0 = DEMO
) -> dict[str, Any]:
    state: dict[str, Any] = {
        "positions": [],
        "orders": [],
        "deals": [],
        "next_ticket": 50001,
        "send_calls": 0,
    }

    def get_terminal_info() -> dict[str, Any]:
        return {"connected": True, "trade_allowed": True, "name": "MetaTrader 5 Demo"}

    def get_account_info() -> dict[str, Any]:
        return {
            "login": 123456,
            "trade_mode": trade_mode,
            "trade_allowed": True,
            "balance": 10_000.0,
            "equity": 10_000.0,
            "margin_free": 10_000.0,
            "currency": "USD",
            "company": "Demo Broker",
            "server": "Demo-Server",
        }

    def symbol_info(sym: str) -> Any:
        return types.SimpleNamespace(
            name=sym,
            point=0.00001,
            digits=5,
            trade_tick_size=0.00001,
            trade_tick_value=1.0,
            trade_tick_value_loss=1.0,
            trade_contract_size=100_000.0,
            trade_stops_level=5,
            trade_freeze_level=0,
            volume_min=0.01,
            volume_max=100.0,
            volume_step=0.01,
        )

    def symbol_info_tick(sym: str) -> Any:
        return types.SimpleNamespace(bid=1.08000, ask=1.08012)

    def positions_get(symbol: str | None = None) -> list[dict[str, Any]]:
        if symbol:
            return [p for p in state["positions"] if p["symbol"] == symbol]
        return list(state["positions"])

    def orders_get(symbol: str | None = None) -> list[dict[str, Any]]:
        return list(state["orders"])

    def history_deals_get(d1: Any, d2: Any) -> list[dict[str, Any]]:
        return list(state["deals"])

    def order_send(req: dict[str, Any]) -> dict[str, Any]:
        state["send_calls"] += 1
        action = req.get("action")
        if action == 6:  # SLTP
            if not sl_modify_succeeds:
                return {"retcode": 10016, "comment": "Invalid stops"}
            for p in state["positions"]:
                if p["ticket"] == req.get("position"):
                    p["sl"] = req.get("sl")
                    p["tp"] = req.get("tp")
            return {"retcode": 10009, "comment": "SL/TP modified"}

        if action == 5:  # PENDING
            t = state["next_ticket"]
            state["next_ticket"] += 1
            state["orders"].append(
                {
                    "ticket": t,
                    "symbol": req["symbol"],
                    "price_open": req["price"],
                    "volume_current": req["volume"],
                    "comment": req.get("comment", ""),
                }
            )
            return {"retcode": 10008, "order": t, "comment": "Placed"}

        if action == 8:  # REMOVE PENDING
            state["orders"] = [o for o in state["orders"] if o["ticket"] != req.get("order")]
            return {"retcode": 10009, "comment": "Removed"}

        # DEAL (open or close)
        if req.get("position"):
            pos_t = req["position"]
            state["positions"] = [p for p in state["positions"] if p["ticket"] != pos_t]
            return {
                "retcode": 10009,
                "price": req["price"],
                "volume": req["volume"],
                "comment": "Closed",
            }

        t = state["next_ticket"]
        state["next_ticket"] += 1
        state["positions"].append(
            {
                "ticket": t,
                "identifier": t,
                "symbol": req["symbol"],
                "type": 0 if req["type"] == 0 else 1,
                "volume": req["volume"],
                "price_open": fill_price,
                "price_current": fill_price,
                "sl": req.get("sl") if with_initial_sl else 0.0,
                "tp": req.get("tp") or 0.0,
                "profit": 0.0,
                "comment": req.get("comment", ""),
            }
        )
        return {
            "retcode": 10009,
            "order": t,
            "deal": t + 1000,
            "price": fill_price,
            "volume": req["volume"],
            "comment": "Executed",
        }

    return {
        "state": state,
        "get_terminal_info": get_terminal_info,
        "get_account_info": get_account_info,
        "symbol_info": symbol_info,
        "symbol_info_tick": symbol_info_tick,
        "positions_get": positions_get,
        "orders_get": orders_get,
        "history_deals_get": history_deals_get,
        "order_send": order_send,
    }


def _issue_m18_approval(risk: Any, tag: str) -> Any:
    req = RiskValidationRequest(
        trade_intent_id=f"ti_m19_{tag}_{uuid.uuid4().hex[:6]}",
        symbol="EURUSD",
        asset_class="FOREX",
        timeframe="H1",
        direction="BUY",
        entry_price=1.08012,
        stop_loss=1.07712,
        take_profit=1.08612,
        strategy_id="TF_01",
        strategy_version="1.0.0",
        validation_status="VALID",
        data_quality=1.0,
        account_context="PAPER",
        bid=1.08000,
        ask=1.08012,
        quote_timestamp_utc=datetime.now(UTC).isoformat(),
        account_override=RiskAccountSnapshot(
            account_context="PAPER",
            account_id="demo_acct",
            currency="USD",
            balance=10_000.0,
            equity=10_000.0,
            free_margin=10_000.0,
            used_margin=0.0,
            leverage=100,
            open_positions=[],
        ),
    )
    res = risk.validate_trade_intent(req)
    assert res.approved is True and res.approved_order is not None
    return res.approved_order


def test_m19_requires_m18_approval_demo_execution_sltp_and_reconciliation(
    monkeypatch: Any,
) -> None:
    app = create_app()
    with TestClient(app) as client:
        services = client.app.state.services
        risk = services.risk_engine
        exec_eng = services.execution
        mt5 = services.mt5

        risk.reset_kill_switch(KillSwitchActionRequest(scope="GLOBAL", confirm=True))
        risk.drawdown.daily_drawdown_pct = 0.0
        risk.drawdown.weekly_drawdown_pct = 0.0
        risk.drawdown.total_drawdown_pct = 0.0

        # 1. Cannot execute without valid M18 approval
        bad_exec = client.post(
            "/api/v1/execution/execute-approved",
            json={"approval_id": "forged_approval_id", "order_type": "MARKET"},
        )
        assert bad_exec.status_code == 403

        # Patch MT5Service with Demo mock
        mocks = _make_demo_mt5_mocks(fill_price=1.08020, with_initial_sl=True)
        for attr in (
            "get_terminal_info",
            "get_account_info",
            "symbol_info",
            "symbol_info_tick",
            "positions_get",
            "orders_get",
            "history_deals_get",
            "order_send",
        ):
            monkeypatch.setattr(mt5, attr, mocks[attr])
        monkeypatch.setattr(mt5, "_connected", True)

        # 2. Execute M18-approved MARKET order on MT5_DEMO + verify slippage
        ao = _issue_m18_approval(risk, "mkt")
        res = client.post(
            "/api/v1/execution/execute-approved",
            json={"approval_id": ao.approval_id, "order_type": "MARKET"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["order"]["status"] == ExecutionOrderStatus.FILLED.value
        assert body["order"]["sl_tp_verified"] is True
        assert body["order"]["slippage_signed"] > 0  # fill 1.08020 > req 1.08012
        ticket = body["position"]["position_ticket"]

        # Replay of same approval_id is rejected
        replay = client.post(
            "/api/v1/execution/execute-approved",
            json={"approval_id": ao.approval_id, "order_type": "MARKET"},
        )
        assert replay.status_code == 200
        assert replay.json()["order"]["status"] == ExecutionOrderStatus.REJECTED.value

        # 3. Never widen BUY SL below M18 approved floor
        widen_res = client.post(
            f"/api/v1/execution/positions/{ticket}/modify-sl",
            json={"sl": 1.07000, "confirm": True},
        )
        assert widen_res.status_code == 400

        # 4. Reconciliation: simulate broker-side manual close -> detected & recorded
        mocks["state"]["positions"].clear()
        rec_res = client.post("/api/v1/execution/reconcile")
        assert rec_res.status_code == 200
        assert rec_res.json()["new_discrepancies"] >= 1

        # 5. Live mode remains disabled by default
        exec_eng.settings.execution_mode = ExecutionMode.MT5_LIVE
        exec_eng.settings.allow_live_execution = False
        ao_live = _issue_m18_approval(risk, "live_blk")
        live_blk = client.post(
            "/api/v1/execution/execute-approved",
            json={"approval_id": ao_live.approval_id, "order_type": "MARKET"},
        )
        assert live_blk.status_code == 200
        assert live_blk.json()["order"]["status"] == ExecutionOrderStatus.REJECTED.value
        exec_eng.settings.execution_mode = ExecutionMode.MT5_DEMO

        # 6. Verify all /api/v1/mt5/* and /api/v1/execution/* endpoints
        assert client.get("/api/v1/mt5/status").status_code == 200
        assert client.get("/api/v1/mt5/account").status_code == 200
        assert client.get("/api/v1/mt5/orders").status_code == 200
        assert client.get("/api/v1/mt5/positions").status_code == 200
        assert client.get("/api/v1/mt5/deals").status_code == 200
        assert client.get("/api/v1/execution/status").status_code == 200
        assert client.get("/api/v1/execution/settings").status_code == 200
        assert client.get("/api/v1/execution/history").status_code == 200
        assert client.get("/api/v1/execution/reconciliation").status_code == 200
        assert client.get("/api/v1/execution/health").status_code == 200


def test_m19_missing_sl_emergency_close(monkeypatch: Any) -> None:
    app = create_app()
    with TestClient(app) as client:
        services = client.app.state.services
        risk = services.risk_engine
        mt5 = services.mt5

        risk.reset_kill_switch(KillSwitchActionRequest(scope="GLOBAL", confirm=True))
        risk.drawdown.daily_drawdown_pct = 0.0
        risk.drawdown.weekly_drawdown_pct = 0.0
        risk.drawdown.total_drawdown_pct = 0.0

        mocks = _make_demo_mt5_mocks(with_initial_sl=False, sl_modify_succeeds=False)
        for attr in (
            "get_terminal_info",
            "get_account_info",
            "symbol_info",
            "symbol_info_tick",
            "positions_get",
            "orders_get",
            "history_deals_get",
            "order_send",
        ):
            monkeypatch.setattr(mt5, attr, mocks[attr])
        monkeypatch.setattr(mt5, "_connected", True)

        ao = _issue_m18_approval(risk, "nosl")
        res = client.post(
            "/api/v1/execution/execute-approved",
            json={"approval_id": ao.approval_id, "order_type": "MARKET"},
        )
        assert res.status_code == 200
        assert res.json()["order"]["status"] == ExecutionOrderStatus.CANCELLED.value
        assert "Emergency closed" in res.json()["order"]["broker_comment"]
