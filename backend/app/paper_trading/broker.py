"""M17 Virtual Paper Broker — strictly isolated from real MT5 order execution."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from app.market_data.engine import MarketDataEngine
from app.paper_trading.models import (
    PaperLogEntry,
    PaperTradingMode,
    SlippageModel,
    VirtualAccount,
    VirtualAccountSettings,
    VirtualOrder,
    VirtualOrderRequest,
    VirtualOrderStatus,
    VirtualOrderType,
    VirtualPosition,
    VirtualPositionStatus,
    VirtualQuote,
    VirtualTrade,
)
from app.research.data_manager import HistoricalDataManager


class VirtualPaperBroker:
    """Simulates realistic Bid/Ask order execution, margin, SL/TP, and virtual accounting."""

    def __init__(
        self,
        market_data: MarketDataEngine,
        data_manager: HistoricalDataManager,
    ) -> None:
        self.market_data = market_data
        self.data_manager = data_manager
        self.account = VirtualAccount()
        self.orders: dict[str, VirtualOrder] = {}
        self.positions: dict[str, VirtualPosition] = {}
        self.trades: list[VirtualTrade] = []
        self.logs: list[PaperLogEntry] = []
        self._idempotency_index: dict[str, str] = {}

    def _log(
        self,
        event_type: str,
        message: str,
        symbol: str | None = None,
        order_id: str | None = None,
        position_id: str | None = None,
        strategy_id: str | None = None,
    ) -> None:
        entry = PaperLogEntry(
            log_id=f"plog_{uuid.uuid4().hex[:10]}",
            event_type=event_type,
            message=message,
            symbol=symbol,
            order_id=order_id,
            position_id=position_id,
            strategy_id=strategy_id,
        )
        self.logs.insert(0, entry)
        if len(self.logs) > 500:
            self.logs = self.logs[:500]

    def get_quote(
        self,
        symbol: str,
        quote_override: VirtualQuote | None = None,
    ) -> VirtualQuote | None:
        """Obtain latest valid quote from M01 or explicit override; never fabricate live prices."""
        if quote_override is not None:
            return quote_override

        try:
            tick = self.market_data.ticks.get_latest_tick(symbol)
        except Exception:
            tick = None

        if tick is None:
            return None

        bid = float(getattr(tick, "bid", 0.0) or 0.0)
        ask = float(getattr(tick, "ask", 0.0) or 0.0)
        if bid <= 0 or ask <= 0 or ask < bid:
            return None

        ts = (
            getattr(tick, "local_receipt_utc", None)
            or getattr(tick, "local_receipt_timestamp_utc", None)
            or getattr(tick, "broker_timestamp_utc", None)
        )
        ts_str = (
            ts.isoformat() if isinstance(ts, datetime) else str(ts or datetime.now(UTC).isoformat())
        )
        age_sec = 0.0
        try:
            dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            age_sec = (datetime.now(UTC) - dt).total_seconds()
        except ValueError:
            age_sec = 0.0

        return VirtualQuote(
            symbol=symbol,
            bid=bid,
            ask=ask,
            timestamp_utc=ts_str,
            source="MT5_LIVE",
            is_stale=age_sec > self.account.settings.max_quote_age_seconds,
        )

    def _slippage_points(self, quote: VirtualQuote, point_size: float) -> float:
        s = self.account.settings
        spread_pts = max(0.0, (quote.ask - quote.bid) / max(point_size, 1e-9))
        if s.slippage_model == SlippageModel.SPREAD_SENSITIVE:
            return max(s.slippage_points, spread_pts * 0.25)
        if s.slippage_model == SlippageModel.VOLATILITY_SENSITIVE:
            return max(s.slippage_points, spread_pts * 0.40)
        return s.slippage_points

    def validate_pre_trade(
        self,
        req: VirtualOrderRequest,
        quote: VirtualQuote | None,
        spec: dict[str, Any],
    ) -> tuple[bool, str, float]:
        """Compatible pre-trade validation hook for M17 (future M18 Risk Engine gate)."""
        s = self.account.settings
        if quote is None:
            return (
                False,
                f"No valid quote available for {req.symbol} (MT5 disconnected or missing tick).",
                0.0,
            )
        if quote.is_stale and req.mode != PaperTradingMode.HISTORICAL_REPLAY:
            return False, f"Stale quote rejected for {req.symbol}.", 0.0
        if quote.bid <= 0 or quote.ask <= 0 or quote.ask < quote.bid:
            return False, f"Invalid bid/ask quote for {req.symbol}.", 0.0

        contract_size = float(spec.get("contract_size", 100_000.0))
        pip_size = float(spec.get("pip_size", 0.0001))

        # Compute or validate volume
        volume = req.volume
        if volume is None:
            risk_amt = self.account.balance * (s.default_risk_pct / 100.0)
            ref_px = quote.ask if req.direction == "BUY" else quote.bid
            sl_dist = abs(ref_px - req.stop_loss) if req.stop_loss else (30.0 * pip_size)
            sl_pips = max(5.0, sl_dist / max(pip_size, 1e-9))
            pip_val_per_lot = pip_size * contract_size
            raw_lot = risk_amt / max(sl_pips * pip_val_per_lot, 1e-6)
            step = max(0.01, s.lot_step)
            volume = round(round(raw_lot / step) * step, 2)

        if volume < s.min_lot_size or volume > s.max_lot_size:
            return (
                False,
                f"Volume {volume} outside allowed bounds [{s.min_lot_size}, {s.max_lot_size}].",
                0.0,
            )

        # Validate SL/TP orientation
        ref_px = quote.ask if req.direction == "BUY" else quote.bid
        if req.stop_loss is not None:
            if req.direction == "BUY" and req.stop_loss >= ref_px:
                return False, "BUY Stop Loss must be below entry price.", 0.0
            if req.direction == "SELL" and req.stop_loss <= ref_px:
                return False, "SELL Stop Loss must be above entry price.", 0.0
        if req.take_profit is not None:
            if req.direction == "BUY" and req.take_profit <= ref_px:
                return False, "BUY Take Profit must be above entry price.", 0.0
            if req.direction == "SELL" and req.take_profit >= ref_px:
                return False, "SELL Take Profit must be below entry price.", 0.0

        # Margin & exposure check
        req_margin = (volume * contract_size * ref_px) / max(1, s.leverage)
        if req_margin > self.account.free_margin:
            return (
                False,
                f"Insufficient virtual free margin (need {req_margin:.2f}, "
                f"have {self.account.free_margin:.2f}).",
                0.0,
            )

        new_exposure_pct = (
            (self.account.used_margin + req_margin) / max(self.account.equity, 1e-6)
        ) * 100.0
        if new_exposure_pct > s.max_exposure_pct:
            return (
                False,
                f"Virtual exposure {new_exposure_pct:.1f}% exceeds "
                f"limit {s.max_exposure_pct:.1f}%.",
                0.0,
            )

        return True, "VALID", volume

    def submit_order(self, req: VirtualOrderRequest) -> VirtualOrder:
        """Submit a market or pending virtual order with idempotency protection."""
        idem_key = req.idempotency_key or f"idem_{uuid.uuid4().hex[:12]}"
        if idem_key in self._idempotency_index:
            existing_oid = self._idempotency_index[idem_key]
            if existing_oid in self.orders:
                return self.orders[existing_oid]

        order_id = f"vord_{uuid.uuid4().hex[:12]}"
        spec = self.data_manager.get_symbol_spec(req.symbol)
        quote = self.get_quote(req.symbol, quote_override=req.quote_override)

        ok, reason, volume = self.validate_pre_trade(req, quote, spec)
        if not ok or quote is None:
            rejected = VirtualOrder(
                order_id=order_id,
                idempotency_key=idem_key,
                strategy_id=req.strategy_id,
                strategy_version=req.strategy_version,
                signal_id=req.signal_id,
                symbol=req.symbol,
                asset_class=req.asset_class,
                timeframe=req.timeframe,
                order_type=req.order_type,
                direction=req.direction,
                requested_entry_price=req.requested_price,
                volume=req.volume or 0.01,
                stop_loss=req.stop_loss,
                take_profit=req.take_profit,
                status=VirtualOrderStatus.REJECTED,
                execution_reason=reason,
                mode=req.mode,
                quote_source=quote.source if quote else "UNAVAILABLE",
            )
            self.orders[order_id] = rejected
            self._idempotency_index[idem_key] = order_id
            self._log(
                "ORDER_REJECTED",
                reason,
                symbol=req.symbol,
                order_id=order_id,
                strategy_id=req.strategy_id,
            )
            return rejected

        # Pending orders wait until price triggers them
        if req.order_type in (
            VirtualOrderType.BUY_LIMIT,
            VirtualOrderType.SELL_LIMIT,
            VirtualOrderType.BUY_STOP,
            VirtualOrderType.SELL_STOP,
        ):
            if req.requested_price is None or req.requested_price <= 0:
                rejected = VirtualOrder(
                    order_id=order_id,
                    idempotency_key=idem_key,
                    strategy_id=req.strategy_id,
                    strategy_version=req.strategy_version,
                    signal_id=req.signal_id,
                    symbol=req.symbol,
                    asset_class=req.asset_class,
                    timeframe=req.timeframe,
                    order_type=req.order_type,
                    direction=req.direction,
                    requested_entry_price=req.requested_price,
                    volume=volume,
                    stop_loss=req.stop_loss,
                    take_profit=req.take_profit,
                    trailing_stop_pips=req.trailing_stop_pips,
                    break_even_trigger_pips=req.break_even_trigger_pips,
                    status=VirtualOrderStatus.REJECTED,
                    execution_reason="Pending order requires a positive requested_price.",
                    mode=req.mode,
                    quote_source=quote.source,
                )
                self.orders[order_id] = rejected
                self._idempotency_index[idem_key] = order_id
                return rejected

            pending = VirtualOrder(
                order_id=order_id,
                idempotency_key=idem_key,
                strategy_id=req.strategy_id,
                strategy_version=req.strategy_version,
                signal_id=req.signal_id,
                symbol=req.symbol,
                asset_class=req.asset_class,
                timeframe=req.timeframe,
                order_type=req.order_type,
                direction=req.direction,
                requested_entry_price=req.requested_price,
                volume=volume,
                stop_loss=req.stop_loss,
                take_profit=req.take_profit,
                trailing_stop_pips=req.trailing_stop_pips,
                break_even_trigger_pips=req.break_even_trigger_pips,
                status=VirtualOrderStatus.PENDING,
                execution_reason=req.entry_reason,
                mode=req.mode,
                quote_source=quote.source,
            )
            self.orders[order_id] = pending
            self._idempotency_index[idem_key] = order_id
            self._log(
                "ORDER_PENDING",
                f"Pending {req.order_type} @ {req.requested_price}",
                symbol=req.symbol,
                order_id=order_id,
                strategy_id=req.strategy_id,
            )
            return pending

        # Market execution
        return self._fill_order(
            order_id=order_id,
            idem_key=idem_key,
            req=req,
            volume=volume,
            quote=quote,
            spec=spec,
        )

    def _fill_order(
        self,
        order_id: str,
        idem_key: str,
        req: VirtualOrderRequest,
        volume: float,
        quote: VirtualQuote,
        spec: dict[str, Any],
    ) -> VirtualOrder:
        point_size = float(spec.get("point_size", 0.00001))
        contract_size = float(spec.get("contract_size", 100_000.0))
        slip_pts = self._slippage_points(quote, point_size)
        slip_px = slip_pts * point_size

        # Bid/Ask execution side
        if req.direction == "BUY":
            fill_price = quote.ask + slip_px
        else:
            fill_price = quote.bid - slip_px

        spread_cost = (quote.ask - quote.bid) * contract_size * volume
        slippage_cost = slip_px * contract_size * volume
        commission_cost = self.account.settings.commission_per_lot * volume

        pos_id = f"vpos_{uuid.uuid4().hex[:12]}"
        now_utc = datetime.now(UTC).isoformat()

        order = VirtualOrder(
            order_id=order_id,
            idempotency_key=idem_key,
            strategy_id=req.strategy_id,
            strategy_version=req.strategy_version,
            signal_id=req.signal_id,
            symbol=req.symbol,
            asset_class=req.asset_class,
            timeframe=req.timeframe,
            order_type=req.order_type,
            direction=req.direction,
            requested_entry_price=req.requested_price
            or (quote.ask if req.direction == "BUY" else quote.bid),
            simulated_fill_price=round(fill_price, 6),
            volume=volume,
            stop_loss=req.stop_loss,
            take_profit=req.take_profit,
            trailing_stop_pips=req.trailing_stop_pips,
            break_even_trigger_pips=req.break_even_trigger_pips,
            spread_cost=round(spread_cost, 4),
            slippage_cost=round(slippage_cost, 4),
            commission_cost=round(commission_cost, 4),
            status=VirtualOrderStatus.FILLED,
            execution_reason=req.entry_reason,
            related_position_id=pos_id,
            mode=req.mode,
            quote_source=quote.source,
            filled_at_utc=now_utc,
        )
        pos = VirtualPosition(
            position_id=pos_id,
            order_id=order_id,
            strategy_id=req.strategy_id,
            strategy_version=req.strategy_version,
            symbol=req.symbol,
            asset_class=req.asset_class,
            timeframe=req.timeframe,
            direction=req.direction,
            entry_price=round(fill_price, 6),
            current_price=round(quote.bid if req.direction == "BUY" else quote.ask, 6),
            volume=volume,
            initial_volume=volume,
            stop_loss=req.stop_loss,
            take_profit=req.take_profit,
            trailing_stop_pips=req.trailing_stop_pips,
            break_even_trigger_pips=req.break_even_trigger_pips,
            commission_cost=round(commission_cost, 4),
            slippage_cost=round(slippage_cost, 4),
            spread_cost=round(spread_cost, 4),
            status=VirtualPositionStatus.OPEN,
            mode=req.mode,
            entry_reason=req.entry_reason,
            opened_at_utc=now_utc,
            updated_at_utc=now_utc,
        )

        self.orders[order_id] = order
        self.positions[pos_id] = pos
        self._idempotency_index[idem_key] = order_id
        self.recalculate_account()
        self._log(
            "ORDER_FILLED",
            f"Filled {req.direction} {volume} {req.symbol} @ {fill_price:.5f}",
            symbol=req.symbol,
            order_id=order_id,
            position_id=pos_id,
            strategy_id=req.strategy_id,
        )
        return order

    def cancel_order(self, order_id: str) -> VirtualOrder | None:
        order = self.orders.get(order_id)
        if order is None:
            return None
        if order.status == VirtualOrderStatus.PENDING:
            order.status = VirtualOrderStatus.CANCELLED
            order.execution_reason = "Cancelled by user."
            self._log(
                "ORDER_CANCELLED", f"Cancelled {order_id}", symbol=order.symbol, order_id=order_id
            )
        return order

    def process_quote_update(self, quote: VirtualQuote) -> list[VirtualTrade]:
        """Trigger pending orders and monitor SL/TP/Trailing/Break-Even for a symbol quote."""
        closed_trades: list[VirtualTrade] = []
        spec = self.data_manager.get_symbol_spec(quote.symbol)
        pip_size = float(spec.get("pip_size", 0.0001))

        # 1. Check pending orders for this symbol
        for order in list(self.orders.values()):
            if order.symbol != quote.symbol or order.status != VirtualOrderStatus.PENDING:
                continue
            req_px = order.requested_entry_price
            if req_px is None:
                continue
            triggered = False
            if order.order_type == VirtualOrderType.BUY_LIMIT and quote.ask <= req_px:
                triggered = True
            elif order.order_type == VirtualOrderType.SELL_LIMIT and quote.bid >= req_px:
                triggered = True
            elif order.order_type == VirtualOrderType.BUY_STOP and quote.ask >= req_px:
                triggered = True
            elif order.order_type == VirtualOrderType.SELL_STOP and quote.bid <= req_px:
                triggered = True

            if triggered:
                req = VirtualOrderRequest(
                    symbol=order.symbol,
                    asset_class=order.asset_class,
                    timeframe=order.timeframe,
                    order_type=VirtualOrderType.MARKET_BUY
                    if order.direction == "BUY"
                    else VirtualOrderType.MARKET_SELL,
                    direction=order.direction,
                    volume=order.volume,
                    requested_price=order.requested_entry_price,
                    stop_loss=order.stop_loss,
                    take_profit=order.take_profit,
                    trailing_stop_pips=order.trailing_stop_pips,
                    break_even_trigger_pips=order.break_even_trigger_pips,
                    strategy_id=order.strategy_id,
                    strategy_version=order.strategy_version,
                    signal_id=order.signal_id,
                    idempotency_key=order.idempotency_key,
                    mode=order.mode,
                    entry_reason=f"Triggered pending {order.order_type}",
                    quote_override=quote,
                )
                self._fill_order(
                    order_id=order.order_id,
                    idem_key=order.idempotency_key,
                    req=req,
                    volume=order.volume,
                    quote=quote,
                    spec=spec,
                )

        # 2. Monitor open positions independently
        for pos in list(self.positions.values()):
            if pos.symbol != quote.symbol or pos.status == VirtualPositionStatus.CLOSED:
                continue
            try:
                exit_px_side = quote.bid if pos.direction == "BUY" else quote.ask
                pos.current_price = round(exit_px_side, 6)
                pos.updated_at_utc = datetime.now(UTC).isoformat()

                # Break-Even
                if pos.break_even_trigger_pips > 0 and not pos.break_even_moved:
                    trigger_dist = pos.break_even_trigger_pips * pip_size
                    if (
                        pos.direction == "BUY" and exit_px_side - pos.entry_price >= trigger_dist
                    ) or (
                        pos.direction == "SELL" and pos.entry_price - exit_px_side >= trigger_dist
                    ):
                        pos.stop_loss = pos.entry_price
                        pos.break_even_moved = True
                        self._log(
                            "BREAK_EVEN",
                            f"Moved SL to entry {pos.entry_price:.5f}",
                            symbol=pos.symbol,
                            position_id=pos.position_id,
                        )

                # Trailing Stop
                if pos.trailing_stop_pips > 0:
                    trail_dist = pos.trailing_stop_pips * pip_size
                    if pos.direction == "BUY":
                        cand_sl = exit_px_side - trail_dist
                        if pos.stop_loss is None or cand_sl > pos.stop_loss:
                            pos.stop_loss = round(cand_sl, 6)
                    else:
                        cand_sl = exit_px_side + trail_dist
                        if pos.stop_loss is None or cand_sl < pos.stop_loss:
                            pos.stop_loss = round(cand_sl, 6)

                # SL / TP check with gap-aware exit price (fills at gapped quote)
                exit_reason: str | None = None
                if pos.stop_loss is not None:
                    if (pos.direction == "BUY" and exit_px_side <= pos.stop_loss) or (
                        pos.direction == "SELL" and exit_px_side >= pos.stop_loss
                    ):
                        exit_reason = "SL"
                if exit_reason is None and pos.take_profit is not None:
                    if (pos.direction == "BUY" and exit_px_side >= pos.take_profit) or (
                        pos.direction == "SELL" and exit_px_side <= pos.take_profit
                    ):
                        exit_reason = "TP"

                if exit_reason is not None:
                    tr = self.close_position(
                        pos.position_id,
                        exit_reason=exit_reason,
                        quote_override=quote,
                    )
                    if tr:
                        closed_trades.append(tr)
            except Exception as exc:
                self._log(
                    "MONITOR_ERROR",
                    f"Position monitor error: {exc}",
                    symbol=pos.symbol,
                    position_id=pos.position_id,
                )

        self.recalculate_account()
        return closed_trades

    def close_position(
        self,
        position_id: str,
        fraction: float = 1.0,
        exit_reason: str = "MANUAL_CLOSE",
        quote_override: VirtualQuote | None = None,
    ) -> VirtualTrade | None:
        pos = self.positions.get(position_id)
        if pos is None or pos.status == VirtualPositionStatus.CLOSED:
            return None

        quote = self.get_quote(pos.symbol, quote_override=quote_override)
        if quote is None:
            return None

        spec = self.data_manager.get_symbol_spec(pos.symbol)
        contract_size = float(spec.get("contract_size", 100_000.0))
        point_size = float(spec.get("point_size", 0.00001))
        slip_px = self._slippage_points(quote, point_size) * point_size

        # Close BUY at Bid - slip; close SELL at Ask + slip
        exit_price = (quote.bid - slip_px) if pos.direction == "BUY" else (quote.ask + slip_px)
        close_vol = round(pos.volume * min(1.0, max(0.01, fraction)), 4)
        if fraction >= 0.999 or close_vol >= pos.volume:
            close_vol = pos.volume
            is_full = True
        else:
            is_full = False

        price_diff = (
            (exit_price - pos.entry_price)
            if pos.direction == "BUY"
            else (pos.entry_price - exit_price)
        )
        gross_pnl = price_diff * contract_size * close_vol
        exit_slip_cost = slip_px * contract_size * close_vol

        # Pro-rata entry costs
        vol_ratio = close_vol / max(pos.volume, 1e-9)
        comm_cost = pos.commission_cost * vol_ratio
        entry_slip = pos.slippage_cost * vol_ratio
        spread_cost = pos.spread_cost * vol_ratio

        now_dt = datetime.now(UTC)
        try:
            open_dt = datetime.fromisoformat(pos.opened_at_utc.replace("Z", "+00:00"))
            holding_sec = max(0.0, (now_dt - open_dt).total_seconds())
            nights = max(0, (now_dt.date() - open_dt.date()).days)
        except ValueError:
            holding_sec = 0.0
            nights = 0

        swap_pts = (
            self.account.settings.swap_long_points
            if pos.direction == "BUY"
            else self.account.settings.swap_short_points
        )
        swap_cost = max(0.0, -swap_pts * point_size * contract_size * close_vol * nights)

        net_pnl = gross_pnl - comm_cost - entry_slip - exit_slip_cost - swap_cost

        trade = VirtualTrade(
            trade_id=f"vtrd_{uuid.uuid4().hex[:12]}",
            position_id=pos.position_id,
            order_id=pos.order_id,
            strategy_id=pos.strategy_id,
            strategy_version=pos.strategy_version,
            symbol=pos.symbol,
            asset_class=pos.asset_class,
            timeframe=pos.timeframe,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=round(exit_price, 6),
            volume=close_vol,
            gross_pnl=round(gross_pnl, 2),
            commission_cost=round(comm_cost, 2),
            slippage_cost=round(entry_slip + exit_slip_cost, 2),
            swap_cost=round(swap_cost, 2),
            spread_cost=round(spread_cost, 2),
            net_pnl=round(net_pnl, 2),
            holding_seconds=round(holding_sec, 1),
            entry_reason=pos.entry_reason,
            exit_reason=exit_reason,
            mode=pos.mode,
            opened_at_utc=pos.opened_at_utc,
            closed_at_utc=now_dt.isoformat(),
        )
        self.trades.insert(0, trade)

        self.account.balance = round(self.account.balance + net_pnl, 2)
        self.account.realized_pnl = round(self.account.realized_pnl + net_pnl, 2)
        if net_pnl >= 0:
            self.account.total_profit = round(self.account.total_profit + net_pnl, 2)
        else:
            self.account.total_loss = round(self.account.total_loss + abs(net_pnl), 2)

        if is_full:
            pos.status = VirtualPositionStatus.CLOSED
            pos.volume = 0.0
            pos.floating_pnl = 0.0
            pos.realized_pnl = round(pos.realized_pnl + net_pnl, 2)
        else:
            pos.volume = round(pos.volume - close_vol, 4)
            pos.status = VirtualPositionStatus.PARTIALLY_CLOSED
            pos.commission_cost = round(pos.commission_cost - comm_cost, 4)
            pos.slippage_cost = round(pos.slippage_cost - entry_slip, 4)
            pos.spread_cost = round(pos.spread_cost - spread_cost, 4)
            pos.realized_pnl = round(pos.realized_pnl + net_pnl, 2)
            pos.partial_close_history.append(
                {
                    "trade_id": trade.trade_id,
                    "volume": close_vol,
                    "exit_price": trade.exit_price,
                    "net_pnl": trade.net_pnl,
                    "closed_at_utc": trade.closed_at_utc,
                }
            )

        pos.updated_at_utc = now_dt.isoformat()
        self.recalculate_account()
        self._log(
            "POSITION_CLOSED",
            f"Closed {pos.symbol} ({exit_reason}) Net PnL ${trade.net_pnl:.2f}",
            symbol=pos.symbol,
            position_id=pos.position_id,
            strategy_id=pos.strategy_id,
        )
        return trade

    def recalculate_account(self) -> VirtualAccount:
        floating = 0.0
        used_margin = 0.0
        lev = max(1, self.account.settings.leverage)
        for pos in self.positions.values():
            if pos.status == VirtualPositionStatus.CLOSED or pos.volume <= 0:
                continue
            spec = self.data_manager.get_symbol_spec(pos.symbol)
            cs = float(spec.get("contract_size", 100_000.0))
            diff = (
                (pos.current_price - pos.entry_price)
                if pos.direction == "BUY"
                else (pos.entry_price - pos.current_price)
            )
            pos_fpnl = diff * cs * pos.volume
            pos.floating_pnl = round(pos_fpnl, 2)
            floating += pos_fpnl
            used_margin += (pos.volume * cs * pos.entry_price) / lev

        self.account.floating_pnl = round(floating, 2)
        self.account.equity = round(self.account.balance + floating, 2)
        self.account.used_margin = round(used_margin, 2)
        self.account.free_margin = round(self.account.equity - used_margin, 2)
        self.account.available_buying_power = round(max(0.0, self.account.free_margin) * lev, 2)
        self.account.exposure_pct = round((used_margin / max(self.account.equity, 1e-6)) * 100.0, 2)
        self.account.peak_equity = max(self.account.peak_equity, self.account.equity)
        dd_pct = (
            ((self.account.peak_equity - self.account.equity) / self.account.peak_equity) * 100.0
            if self.account.peak_equity > 0
            else 0.0
        )
        self.account.current_drawdown_pct = round(max(0.0, dd_pct), 2)
        self.account.max_drawdown_pct = round(
            max(self.account.max_drawdown_pct, self.account.current_drawdown_pct), 2
        )
        self.account.updated_at_utc = datetime.now(UTC).isoformat()
        return self.account

    def reset_account(self, new_settings: VirtualAccountSettings | None = None) -> VirtualAccount:
        if new_settings is not None:
            self.account.settings = new_settings
        init_bal = self.account.settings.initial_balance
        self.account = VirtualAccount(
            account_id=self.account.account_id,
            currency=self.account.settings.currency,
            initial_balance=init_bal,
            balance=init_bal,
            equity=init_bal,
            free_margin=init_bal,
            peak_equity=init_bal,
            available_buying_power=init_bal * self.account.settings.leverage,
            settings=self.account.settings,
        )
        self._log(
            "ACCOUNT_RESET",
            f"Virtual account reset to {init_bal:.2f} {self.account.currency} "
            "(historical trades preserved).",
        )
        return self.account
