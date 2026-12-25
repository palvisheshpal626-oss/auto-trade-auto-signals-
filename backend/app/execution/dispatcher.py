"""M19 MT5 Order Dispatcher — Enforces M18 Approval, Slippage Logging & SL/TP Protection."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from tenacity import retry, retry_if_result, stop_after_attempt, wait_exponential

from app.execution.models import (
    AccountTradeMode,
    ErrorClassification,
    ExecutionMode,
    ExecutionOrderStatus,
    MT5ActivePosition,
    MT5ExecutionOrder,
    PositionManagementSettings,
)
from app.execution.position_manager import ActivePositionManager
from app.market_data.mt5_service import MT5Service
from app.risk.engine import IndependentRiskEngine
from app.risk.models import ApprovedOrder


class MT5OrderDispatcher:
    """Dispatches M18-approved orders to MT5 with verification, retries, and SL/TP guard."""

    def __init__(
        self,
        mt5: MT5Service,
        risk_engine: IndependentRiskEngine,
        pos_manager: ActivePositionManager,
    ) -> None:
        self.mt5 = mt5
        self.risk_engine = risk_engine
        self.pos_manager = pos_manager
        self._dispatched_idempotency: set[str] = set()

    def detect_account_trade_mode(self) -> AccountTradeMode:
        acct = self.mt5.get_account_info()
        if not acct:
            return AccountTradeMode.UNKNOWN
        tm = acct.get("trade_mode")
        if tm in (0, "DEMO"):
            return AccountTradeMode.DEMO
        if tm in (1, "CONTEST"):
            return AccountTradeMode.CONTEST
        if tm in (2, "REAL"):
            return AccountTradeMode.REAL
        return AccountTradeMode.UNKNOWN

    def execute_approved_order(
        self,
        approved: ApprovedOrder,
        settings: PositionManagementSettings,
        order_type: str = "MARKET",
        requested_price: float | None = None,
    ) -> tuple[MT5ExecutionOrder, MT5ActivePosition | None, str]:
        """Verify M18 ApprovedOrder, dispatch to MT5, verify fill, and ensure SL/TP."""
        internal_oid = f"mord_{uuid.uuid4().hex[:12]}"
        now_utc = datetime.now(UTC).isoformat()

        base_order = MT5ExecutionOrder(
            internal_order_id=internal_oid,
            approval_id=approved.approval_id,
            trade_intent_id=approved.trade_intent_id,
            idempotency_key=approved.idempotency_key,
            execution_mode=settings.execution_mode,
            symbol=approved.symbol,
            direction=approved.direction,
            order_type=order_type,
            requested_volume=approved.approved_volume,
            remaining_volume=approved.approved_volume,
            requested_price=requested_price or approved.entry_price,
            requested_sl=approved.stop_loss,
            requested_tp=approved.take_profit,
            strategy_id=approved.strategy_id,
            phase_id="CYCLE_13_FRESH_DEMO",
            active_risk_mode=approved.active_risk_mode,
            decision_provenance=approved.decision_provenance,
            created_at_utc=now_utc,
            updated_at_utc=now_utc,
        )

        # 1. Execution mode separation & live safety guard
        if settings.execution_mode == ExecutionMode.PAPER:
            base_order.status = ExecutionOrderStatus.REJECTED
            base_order.broker_comment = "Cannot dispatch PAPER mode order to MT5."
            base_order.error_classification = ErrorClassification.NON_RETRYABLE
            return base_order, None, base_order.broker_comment

        if settings.execution_mode == ExecutionMode.MT5_LIVE and not settings.allow_live_execution:
            base_order.status = ExecutionOrderStatus.REJECTED
            base_order.broker_comment = "MT5_LIVE execution is disabled by default safety policy."
            base_order.error_classification = ErrorClassification.NON_RETRYABLE
            return base_order, None, base_order.broker_comment

        # 2. Idempotency check before consuming token
        if approved.idempotency_key in self._dispatched_idempotency:
            base_order.status = ExecutionOrderStatus.REJECTED
            base_order.broker_comment = f"Duplicate idempotency key: {approved.idempotency_key}"
            base_order.error_classification = ErrorClassification.NON_RETRYABLE
            return base_order, None, base_order.broker_comment

        # 3. Mandatory M18 HMAC & Kill-Switch Verification
        ok_m18, msg_m18 = self.risk_engine.verify_approved_order(
            approved,
            account_id=approved.account_id,
            symbol=approved.symbol,
            volume=approved.approved_volume,
            consume=True,
        )
        if not ok_m18:
            base_order.status = ExecutionOrderStatus.REJECTED
            base_order.broker_comment = f"M18 verification failed: {msg_m18}"
            base_order.error_classification = ErrorClassification.REQUIRES_REAPPROVAL
            return base_order, None, base_order.broker_comment

        # 4. MT5 Terminal & Account Authorization Check
        term = self.mt5.get_terminal_info()
        acct = self.mt5.get_account_info()
        if not term or not term.get("connected") or not acct:
            base_order.status = ExecutionOrderStatus.REJECTED
            base_order.broker_comment = "MT5 terminal/broker session not connected."
            base_order.error_classification = ErrorClassification.RETRYABLE
            return base_order, None, base_order.broker_comment

        if not acct.get("trade_allowed", False):
            base_order.status = ExecutionOrderStatus.REJECTED
            base_order.broker_comment = "Broker account trading permission disabled."
            base_order.error_classification = ErrorClassification.NON_RETRYABLE
            return base_order, None, base_order.broker_comment

        acct_mode = self.detect_account_trade_mode()
        if settings.execution_mode == ExecutionMode.MT5_DEMO and acct_mode == AccountTradeMode.REAL:
            base_order.status = ExecutionOrderStatus.REJECTED
            base_order.broker_comment = (
                "Safety block: REAL account connected while in MT5_DEMO mode."
            )
            base_order.error_classification = ErrorClassification.NON_RETRYABLE
            return base_order, None, base_order.broker_comment

        # 5. Symbol info & live tick verification
        sym_info = self.mt5.symbol_info(approved.symbol)
        tick = self.mt5.symbol_info_tick(approved.symbol)
        if sym_info is None or tick is None:
            base_order.status = ExecutionOrderStatus.REJECTED
            base_order.broker_comment = f"Symbol/tick unavailable on MT5 for {approved.symbol}."
            base_order.error_classification = ErrorClassification.NON_RETRYABLE
            return base_order, None, base_order.broker_comment

        bid = float(getattr(tick, "bid", 0.0) or 0.0)
        ask = float(getattr(tick, "ask", 0.0) or 0.0)
        point = float(getattr(sym_info, "point", 0.00001) or 0.00001)
        digits = int(getattr(sym_info, "digits", 5) or 5)
        base_order.spread_at_submission = round((ask - bid) / max(point, 1e-12), 2)

        consts = self.mt5.get_trade_constants()
        is_buy = approved.direction == "BUY"
        is_market = order_type.upper() == "MARKET"
        req_px = round(
            (ask if is_buy else bid)
            if is_market
            else float(requested_price or approved.entry_price),
            digits,
        )
        base_order.requested_price = req_px

        mt5_type = (
            (consts["ORDER_TYPE_BUY"] if is_buy else consts["ORDER_TYPE_SELL"])
            if is_market
            else (
                consts["ORDER_TYPE_BUY_LIMIT"]
                if (order_type.upper() == "LIMIT" and is_buy)
                else consts["ORDER_TYPE_SELL_LIMIT"]
                if order_type.upper() == "LIMIT"
                else consts["ORDER_TYPE_BUY_STOP"]
                if is_buy
                else consts["ORDER_TYPE_SELL_STOP"]
            )
        )

        mt5_req: dict[str, Any] = {
            "action": consts["TRADE_ACTION_DEAL"] if is_market else consts["TRADE_ACTION_PENDING"],
            "symbol": approved.symbol,
            "volume": float(approved.approved_volume),
            "type": mt5_type,
            "price": req_px,
            "sl": round(float(approved.stop_loss), digits),
            "deviation": 20,
            "type_time": consts["ORDER_TIME_GTC"],
            "comment": f"M19_{approved.approval_id[:12]}",
        }
        if approved.take_profit is not None:
            mt5_req["tp"] = round(float(approved.take_profit), digits)
        mt5_req["type_filling"] = self.mt5.select_filling_mode(approved.symbol, mt5_req)

        # 6. Bounded retry dispatch with pre-retry duplicate check on broker
        retryable_codes = {
            consts["TRADE_RETCODE_REQUOTE"],
            consts["TRADE_RETCODE_PRICE_OFF"],
            consts["TRADE_RETCODE_CONNECTION"],
        }

        def _should_retry(res: dict[str, Any] | None) -> bool:
            if res is None:
                return True
            return int(res.get("retcode", -1)) in retryable_codes

        @retry(
            stop=stop_after_attempt(settings.max_retries),
            wait=wait_exponential(multiplier=0.2, min=0.2, max=1.5),
            retry=retry_if_result(_should_retry),
            reraise=False,
        )
        def _send_with_check() -> dict[str, Any] | None:
            # Before any retry, check broker for existing order/deal with our comment
            comment_tag = mt5_req["comment"]
            for o in self.mt5.orders_get(approved.symbol):
                if o.get("comment") == comment_tag:
                    return {
                        "retcode": consts["TRADE_RETCODE_PLACED"],
                        "order": o.get("ticket"),
                        "price": o.get("price_open", req_px),
                        "volume": o.get("volume_current", approved.approved_volume),
                        "comment": "Recovered existing order on broker",
                    }
            deals = self.mt5.history_deals_get(
                datetime.now(UTC) - timedelta(minutes=2),
                datetime.now(UTC) + timedelta(minutes=1),
            )
            for d in deals:
                if d.get("comment") == comment_tag:
                    return {
                        "retcode": consts["TRADE_RETCODE_DONE"],
                        "order": d.get("order"),
                        "deal": d.get("ticket"),
                        "price": d.get("price", req_px),
                        "volume": d.get("volume", approved.approved_volume),
                        "comment": "Recovered existing deal on broker",
                    }
            return self.mt5.order_send(mt5_req)

        res = _send_with_check()
        if res is not None and int(res.get("retcode", -1)) == 10030:
            tried = {mt5_req.get("type_filling")}
            for alt in (
                consts["ORDER_FILLING_IOC"],
                consts["ORDER_FILLING_FOK"],
                consts["ORDER_FILLING_RETURN"],
            ):
                if alt in tried:
                    continue
                mt5_req["type_filling"] = alt
                alt_res = self.mt5.order_send(mt5_req)
                if alt_res is not None:
                    res = alt_res
                    if int(res.get("retcode", -1)) != 10030:
                        break
        self._dispatched_idempotency.add(approved.idempotency_key)

        if res is None:
            base_order.status = ExecutionOrderStatus.REJECTED
            base_order.broker_comment = "MT5 order_send returned None."
            base_order.error_classification = ErrorClassification.RETRYABLE
            return base_order, None, base_order.broker_comment

        ret = int(res.get("retcode", -1))
        base_order.retcode = ret
        base_order.broker_comment = str(res.get("comment", ""))
        base_order.broker_order_ticket = int(res["order"]) if res.get("order") else None
        base_order.broker_deal_ticket = int(res["deal"]) if res.get("deal") else None
        base_order.updated_at_utc = datetime.now(UTC).isoformat()

        if ret == consts["TRADE_RETCODE_PLACED"]:
            base_order.status = ExecutionOrderStatus.PENDING
            return base_order, None, "Pending order placed on MT5."

        if ret not in (consts["TRADE_RETCODE_DONE"], consts["TRADE_RETCODE_DONE_PARTIAL"]):
            base_order.status = ExecutionOrderStatus.REJECTED
            base_order.error_classification = (
                ErrorClassification.RETRYABLE
                if ret in retryable_codes
                else ErrorClassification.NON_RETRYABLE
            )
            if ret == 10027:
                msg = (
                    "MT5 order rejected (retcode=10027): AutoTrading is disabled by client "
                    "(terminal_info.trade_allowed=False). Enable 'Algo Trading' (Ctrl+E) in "
                    "the MetaTrader 5 desktop toolbar."
                )
            elif ret == 10030:
                msg = (
                    f"MT5 order rejected (retcode=10030) for {approved.symbol}: "
                    f"Unsupported filling mode {mt5_req.get('type_filling')} "
                    f"({base_order.broker_comment})."
                )
            else:
                msg = (
                    f"MT5 order rejected (retcode={ret}) for {approved.symbol} "
                    f"({approved.direction} {approved.approved_volume} lots, "
                    f"filling={mt5_req.get('type_filling')}): {base_order.broker_comment}"
                )
            return (
                base_order,
                None,
                msg,
            )

        # 7. Execution Verification & Slippage Calculation
        exec_vol = float(res.get("volume", approved.approved_volume) or approved.approved_volume)
        fill_px = float(res.get("price", req_px) or req_px)
        slip_signed = (fill_px - req_px) if is_buy else (req_px - fill_px)

        base_order.executed_volume = exec_vol
        base_order.remaining_volume = max(0.0, round(approved.approved_volume - exec_vol, 4))
        base_order.actual_fill_price = fill_px
        base_order.slippage_signed = round(slip_signed, digits)
        base_order.slippage_abs = round(abs(slip_signed), digits)
        base_order.status = (
            ExecutionOrderStatus.PARTIAL_FILL
            if ret == consts["TRADE_RETCODE_DONE_PARTIAL"] or base_order.remaining_volume > 1e-6
            else ExecutionOrderStatus.FILLED
        )

        # 8. Verify Actual Position & Mandatory SL/TP Protection
        broker_pos = None
        for p in self.mt5.positions_get(approved.symbol):
            if (
                p.get("ticket") == base_order.broker_order_ticket
                or p.get("identifier") == base_order.broker_order_ticket
                or p.get("comment") == mt5_req["comment"]
            ):
                broker_pos = p
                break
        if broker_pos is None:
            positions_sym = self.mt5.positions_get(approved.symbol)
            if positions_sym:
                broker_pos = positions_sym[-1]

        pos_ticket = (
            int(broker_pos["ticket"])
            if broker_pos and broker_pos.get("ticket")
            else int(base_order.broker_order_ticket or 0)
        )
        base_order.position_ticket = pos_ticket

        active_pos = MT5ActivePosition(
            internal_trade_id=f"mtrd_{uuid.uuid4().hex[:10]}",
            internal_order_id=internal_oid,
            position_ticket=pos_ticket,
            symbol=approved.symbol,
            direction=approved.direction,
            volume=exec_vol,
            initial_volume=exec_vol,
            entry_price=fill_px,
            current_price=fill_px,
            sl=float(broker_pos["sl"])
            if broker_pos and float(broker_pos.get("sl", 0.0)) > 0
            else None,
            tp=float(broker_pos["tp"])
            if broker_pos and float(broker_pos.get("tp", 0.0)) > 0
            else None,
            approved_sl_floor=approved.stop_loss,
            phase_id="CYCLE_13_FRESH_DEMO",
            active_risk_mode=approved.active_risk_mode,
            configured_tp_money=(
                approved.money_management.get("requested_tp_amount")
                if approved.money_management
                else None
            ),
            configured_sl_money=(
                approved.money_management.get("requested_sl_amount")
                if approved.money_management
                else None
            ),
            decision_provenance=approved.decision_provenance,
            strategy_id=approved.strategy_id,
            execution_mode=settings.execution_mode,
            trailing_enabled=settings.trailing_enabled,
            trailing_distance_pips=settings.trailing_distance_pips,
        )

        # If SL is missing on broker position, perform bounded SL/TP attachment retries
        if active_pos.sl is None:
            attached = False
            for _ in range(settings.sl_tp_attach_retries):
                ok_sl, _ = self.pos_manager.modify_sl_tp(
                    active_pos,
                    new_sl=approved.stop_loss,
                    new_tp=approved.take_profit,
                    enforce_m18_floor=False,
                )
                if ok_sl:
                    attached = True
                    break
            if not attached:
                # Emergency close procedure if protection cannot be established
                ok_close, close_msg, _ = self.pos_manager.close_position(
                    active_pos, fraction=1.0, exit_reason="EMERGENCY_NO_SL"
                )
                if ok_close:
                    base_order.status = ExecutionOrderStatus.CANCELLED
                    base_order.broker_comment = "Emergency closed: SL protection failed."
                    return base_order, None, base_order.broker_comment
                active_pos.is_critical_unprotected = True
                active_pos.status = "CRITICAL_UNPROTECTED"
                base_order.status = ExecutionOrderStatus.CRITICAL_UNPROTECTED
                base_order.error_classification = ErrorClassification.CRITICAL_UNPROTECTED_POSITION
                return (
                    base_order,
                    active_pos,
                    f"CRITICAL: Unprotected position & emergency close failed: {close_msg}",
                )

        active_pos.sl_tp_verified = True
        base_order.actual_sl = active_pos.sl
        base_order.actual_tp = active_pos.tp
        base_order.sl_tp_verified = True
        return base_order, active_pos, "Executed and verified with SL/TP protection."
