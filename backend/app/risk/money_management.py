"""Custom Money-Based Stop Loss & Take Profit Calculator with MT5 Broker Validation."""

from __future__ import annotations

import math
from typing import Any

from app.market_data.mt5_service import MT5Service
from app.risk.models import MoneyManagementSettings, MoneySLTPQuote, RiskMode


class MoneyManagementCalculator:
    """Translates monetary SL/TP targets into broker-validated MT5 price levels."""

    def __init__(self, mt5: MT5Service, market_data: Any = None) -> None:
        self.mt5 = mt5
        self.market_data = market_data

    def _get_specs(self, symbol: str) -> dict[str, Any]:
        raw = self.mt5.symbol_info(symbol)
        if raw is not None:
            point = float(getattr(raw, "point", 0.00001) or 0.00001)
            digits = int(getattr(raw, "digits", 5) or 5)
            tick_size = float(getattr(raw, "trade_tick_size", 0.0) or point)
            tick_value = float(getattr(raw, "trade_tick_value", 0.0) or 0.0)
            contract_size = float(getattr(raw, "trade_contract_size", 0.0) or 0.0)
            stops_pts = float(getattr(raw, "trade_stops_level", 0) or 0)
            freeze_pts = float(getattr(raw, "trade_freeze_level", 0) or 0)
            vol_min = float(getattr(raw, "volume_min", 0.01) or 0.01)
            vol_max = float(getattr(raw, "volume_max", 100.0) or 100.0)
            vol_step = float(getattr(raw, "volume_step", 0.01) or 0.01)
            trade_mode = int(getattr(raw, "trade_mode", 4) or 0)
            return {
                "source": "MT5_LIVE_SPEC",
                "point": point,
                "digits": digits,
                "tick_size": tick_size,
                "tick_value": tick_value,
                "contract_size": contract_size,
                "stops_level_points": stops_pts,
                "freeze_level_points": freeze_pts,
                "volume_min": vol_min,
                "volume_max": vol_max,
                "volume_step": vol_step,
                "trade_mode": trade_mode,
            }

        # Fallback to M01 discovered symbol metadata if available
        if self.market_data is not None and hasattr(self.market_data, "symbols"):
            sym = self.market_data.symbols.get_symbol(symbol)
            if sym is not None:
                return {
                    "source": "M01_CACHED_SPEC",
                    "point": float(sym.point),
                    "digits": int(sym.digits),
                    "tick_size": float(sym.tick_size or sym.point),
                    "tick_value": float(sym.tick_value or 1.0),
                    "contract_size": float(sym.contract_size or 100_000.0),
                    "stops_level_points": 0.0,
                    "freeze_level_points": 0.0,
                    "volume_min": float(sym.volume_min),
                    "volume_max": float(sym.volume_max),
                    "volume_step": float(sym.volume_step),
                    "trade_mode": int(sym.trade_mode),
                }

        # Safe default only for offline formula preview
        is_jpy = "JPY" in symbol.upper()
        is_crypto = any(c in symbol.upper() for c in ("BTC", "ETH", "SOL", "XRP", "LTC"))
        point = 0.01 if is_crypto else (0.001 if is_jpy else 0.00001)
        digits = 2 if is_crypto else (3 if is_jpy else 5)
        return {
            "source": "OFFLINE_ESTIMATE",
            "point": point,
            "digits": digits,
            "tick_size": point,
            "tick_value": 1.0,
            "contract_size": 1.0 if is_crypto else 100_000.0,
            "stops_level_points": 0.0,
            "freeze_level_points": 0.0,
            "volume_min": 0.01,
            "volume_max": 100.0,
            "volume_step": 0.01,
            "trade_mode": 4,
        }

    def is_applicable(
        self,
        settings: MoneyManagementSettings,
        strategy_id: str,
        symbol: str,
        is_existing_position: bool = False,
    ) -> bool:
        if settings.active_risk_mode != RiskMode.FIXED_MONEY_SL_TP:
            return False
        if not settings.enable_money_tp and not settings.enable_money_sl:
            return False
        if is_existing_position and not settings.apply_to_existing_positions:
            return False
        if not is_existing_position and not settings.apply_to_new_trades:
            return False
        if not settings.apply_to_all_strategies and strategy_id not in settings.selected_strategies:
            return False
        if not settings.apply_to_all_symbols and symbol not in settings.selected_symbols:
            return False
        return True

    def calculate_quote(
        self,
        symbol: str,
        direction: str,
        volume: float,
        entry_price: float,
        tp_amount: float | None,
        sl_amount: float | None,
        account_currency: str = "USD",
        commission_per_lot: float = 0.0,
        conversion_rate: float = 1.0,
    ) -> MoneySLTPQuote:
        specs = self._get_specs(symbol)
        point = specs["point"]
        digits = specs["digits"]
        tick_size = specs["tick_size"]
        tick_value = specs["tick_value"]
        if tick_value <= 0:
            tick_value = (
                specs["contract_size"] * tick_size * conversion_rate
                if specs["contract_size"] > 0
                else 1.0
            )
        money_per_tick = tick_value * volume

        errors: list[str] = []
        warnings: list[str] = []

        if specs["source"] == "OFFLINE_ESTIMATE":
            warnings.append(
                "MT5 disconnected: using offline symbol estimate; re-verify when MT5 connects."
            )
        if specs["trade_mode"] == 0:
            errors.append(f"Symbol {symbol} trading is disabled by broker (trade_mode=0).")
        if volume < specs["volume_min"] or volume > specs["volume_max"]:
            errors.append(
                f"Volume {volume} outside broker bounds "
                f"[{specs['volume_min']}, {specs['volume_max']}]."
            )
        v_step = specs["volume_step"]
        if v_step > 0:
            steps = round(volume / v_step)
            if abs(volume - steps * v_step) > 1e-6:
                errors.append(f"Volume {volume} is not aligned to broker volume_step {v_step}.")

        est_comm = round(commission_per_lot * volume, 2)
        stops_dist = specs["stops_level_points"] * point
        is_buy = direction.upper() == "BUY"

        consts = self.mt5.get_trade_constants()
        mt5_action = consts["ORDER_TYPE_BUY"] if is_buy else consts["ORDER_TYPE_SELL"]
        calc_method = "SPEC_TICK_VALUE_FORMULA"

        tp_price: float | None = None
        gross_tp: float | None = None
        net_tp: float | None = None
        tp_diff: float | None = None

        if tp_amount is not None and tp_amount > 0:
            gross_needed = tp_amount + est_comm
            ticks = gross_needed / max(money_per_tick, 1e-12)
            delta = ticks * tick_size
            raw_tp = entry_price + delta if is_buy else entry_price - delta
            tp_price = round(round(raw_tp / tick_size) * tick_size, digits)
            if tp_price <= 0:
                errors.append(f"Calculated TP price {tp_price} is non-positive.")
            else:
                mt5_profit = self.mt5.order_calc_profit(
                    mt5_action, symbol, volume, entry_price, tp_price
                )
                if mt5_profit is not None:
                    calc_method = "MT5_ORDER_CALC_PROFIT"
                    gross_tp = round(float(mt5_profit), 2)
                else:
                    gross_tp = round((abs(tp_price - entry_price) / tick_size) * money_per_tick, 2)
                net_tp = round(gross_tp - est_comm, 2)
                tp_diff = round(net_tp - tp_amount, 2)
                if stops_dist > 0 and abs(tp_price - entry_price) < stops_dist:
                    errors.append(
                        f"TP distance {abs(tp_price - entry_price):.{digits}f} "
                        f"< broker stops_level {stops_dist:.{digits}f}."
                    )

        sl_price: float | None = None
        gross_sl: float | None = None
        net_sl: float | None = None
        sl_diff: float | None = None

        if sl_amount is not None and sl_amount > 0:
            gross_budget = max(sl_amount - est_comm, 0.01)
            ticks = gross_budget / max(money_per_tick, 1e-12)
            delta = ticks * tick_size
            raw_sl = entry_price - delta if is_buy else entry_price + delta
            # Snap conservatively toward entry so rounding never silently widens risk
            if is_buy:
                sl_price = round(math.ceil(raw_sl / tick_size) * tick_size, digits)
            else:
                sl_price = round(math.floor(raw_sl / tick_size) * tick_size, digits)
            if sl_price <= 0:
                errors.append(f"Calculated SL price {sl_price} is non-positive.")
            else:
                mt5_loss = self.mt5.order_calc_profit(
                    mt5_action, symbol, volume, entry_price, sl_price
                )
                if mt5_loss is not None:
                    calc_method = "MT5_ORDER_CALC_PROFIT"
                    gross_sl = round(abs(float(mt5_loss)), 2)
                else:
                    gross_sl = round((abs(entry_price - sl_price) / tick_size) * money_per_tick, 2)
                net_sl = round(gross_sl + est_comm, 2)
                sl_diff = round(net_sl - sl_amount, 2)
                if stops_dist > 0 and abs(entry_price - sl_price) < stops_dist:
                    errors.append(
                        f"SL distance {abs(entry_price - sl_price):.{digits}f} "
                        f"< broker stops_level {stops_dist:.{digits}f}."
                    )
                if net_sl > sl_amount + 0.05:
                    warnings.append(
                        f"Estimated net SL ({net_sl:.2f}) exceeds requested limit "
                        f"({sl_amount:.2f}) due to commission/tick granularity."
                    )

        return MoneySLTPQuote(
            symbol=symbol,
            direction=direction.upper(),
            volume=volume,
            entry_price=entry_price,
            account_currency=account_currency,
            requested_tp_amount=tp_amount,
            requested_sl_amount=sl_amount,
            calculated_tp_price=tp_price,
            calculated_sl_price=sl_price,
            estimated_gross_tp_money=gross_tp,
            estimated_gross_sl_money=gross_sl,
            estimated_commission=est_comm,
            estimated_swap=0.0,
            estimated_net_tp_money=net_tp,
            estimated_net_sl_money=net_sl,
            tp_diff_amount=tp_diff,
            sl_diff_amount=sl_diff,
            calculation_method=calc_method,
            broker_stops_level_points=specs["stops_level_points"],
            broker_freeze_level_points=specs["freeze_level_points"],
            broker_tick_size=tick_size,
            broker_tick_value=tick_value,
            broker_contract_size=specs["contract_size"],
            broker_valid=len(errors) == 0,
            validation_errors=errors,
            warnings=warnings,
        )
