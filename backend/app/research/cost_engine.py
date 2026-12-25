"""M15 Realistic Transaction Cost Engine."""

from __future__ import annotations

from datetime import datetime

from app.research.models import (
    CostSource,
    SlippageScenario,
    TransactionCostConfig,
)

SLIPPAGE_SCENARIO_POINTS: dict[SlippageScenario, float] = {
    SlippageScenario.NORMAL: 2.0,
    SlippageScenario.ELEVATED: 6.0,
    SlippageScenario.SEVERE: 15.0,
}


class TransactionCostEngine:
    """Models realistic spread, commission, slippage, swap, and conservative intrabar fills."""

    def resolve_effective_config(
        self,
        cost_cfg: TransactionCostConfig,
        symbol_spec: dict[str, object],
        bar_spread_points: float | None = None,
    ) -> TransactionCostConfig:
        """Merge user overrides with broker specifications or explicit estimates."""
        spread_pts = cost_cfg.spread_points
        source = cost_cfg.cost_source
        if spread_pts is None:
            if bar_spread_points is not None and bar_spread_points > 0:
                spread_pts = float(bar_spread_points)
                source = CostSource.BROKER_SPEC
            else:
                spread_pts = float(symbol_spec.get("spread_points", 12.0))
                source = (
                    CostSource.BROKER_SPEC
                    if symbol_spec.get("cost_source") == "BROKER_SPEC"
                    else CostSource.ESTIMATED
                )

        return cost_cfg.model_copy(
            update={
                "spread_points": spread_pts,
                "contract_size": float(symbol_spec.get("contract_size", cost_cfg.contract_size)),
                "pip_size": float(symbol_spec.get("pip_size", cost_cfg.pip_size)),
                "point_size": float(symbol_spec.get("point_size", cost_cfg.point_size)),
                "tick_value": float(symbol_spec.get("tick_value", cost_cfg.tick_value)),
                "cost_source": source,
            }
        )

    def slippage_points(self, cfg: TransactionCostConfig) -> float:
        if cfg.slippage_points_override is not None:
            return float(cfg.slippage_points_override)
        return SLIPPAGE_SCENARIO_POINTS.get(cfg.slippage_scenario, 2.0)

    def calculate_trade_costs(
        self,
        direction: str,
        lot_size: float,
        entry_time_utc: str,
        exit_time_utc: str,
        cfg: TransactionCostConfig,
        bar_spread_points: float | None = None,
    ) -> dict[str, float]:
        """Calculate spread, commission, slippage, and overnight swap costs in account currency."""
        spread_pts = (
            float(bar_spread_points)
            if bar_spread_points is not None and bar_spread_points > 0
            else float(cfg.spread_points or 12.0)
        )
        slip_pts = self.slippage_points(cfg)

        point_value_per_lot = cfg.point_size * cfg.contract_size * cfg.quote_to_account_rate
        spread_cost = spread_pts * point_value_per_lot * lot_size
        slippage_cost = slip_pts * point_value_per_lot * lot_size * 2.0  # entry + exit
        commission_cost = cfg.commission_per_lot * lot_size

        nights = self._overnight_days(entry_time_utc, exit_time_utc)
        swap_pts = cfg.swap_long_points if direction == "BUY" else cfg.swap_short_points
        swap_cost = max(0.0, -swap_pts * point_value_per_lot * lot_size * nights)

        return {
            "spread_cost": round(spread_cost, 4),
            "commission_cost": round(commission_cost, 4),
            "slippage_cost": round(slippage_cost, 4),
            "swap_cost": round(swap_cost, 4),
        }

    def entry_fill_price(
        self,
        direction: str,
        mid_or_bid: float,
        cfg: TransactionCostConfig,
    ) -> float:
        """BUY fills at Ask (price + half/full spread + slippage); SELL fills at Bid - slippage."""
        half_spread = ((cfg.spread_points or 12.0) * cfg.point_size) * 0.5
        slip = self.slippage_points(cfg) * cfg.point_size
        if direction == "BUY":
            return mid_or_bid + half_spread + slip
        return mid_or_bid - half_spread - slip

    def exit_fill_price(
        self,
        direction: str,
        mid_or_bid: float,
        cfg: TransactionCostConfig,
    ) -> float:
        """BUY exits at Bid - slippage; SELL exits at Ask + slippage."""
        half_spread = ((cfg.spread_points or 12.0) * cfg.point_size) * 0.5
        slip = self.slippage_points(cfg) * cfg.point_size
        if direction == "BUY":
            return mid_or_bid - half_spread - slip
        return mid_or_bid + half_spread + slip

    @staticmethod
    def resolve_intrabar_sl_tp(
        direction: str,
        bar_high: float,
        bar_low: float,
        sl_price: float | None,
        tp_price: float | None,
    ) -> tuple[str | None, float | None, bool]:
        """Conservative intrabar fill rule: if both SL and TP are hit in one bar, SL wins."""
        if direction == "BUY":
            hit_sl = sl_price is not None and bar_low <= sl_price
            hit_tp = tp_price is not None and bar_high >= tp_price
        else:
            hit_sl = sl_price is not None and bar_high >= sl_price
            hit_tp = tp_price is not None and bar_low <= tp_price

        if hit_sl and hit_tp:
            return "SL", sl_price, True
        if hit_sl:
            return "SL", sl_price, False
        if hit_tp:
            return "TP", tp_price, False
        return None, None, False

    @staticmethod
    def _overnight_days(entry_utc: str, exit_utc: str) -> int:
        try:
            d1 = datetime.fromisoformat(entry_utc.replace("Z", "+00:00")).date()
            d2 = datetime.fromisoformat(exit_utc.replace("Z", "+00:00")).date()
            return max(0, (d2 - d1).days)
        except Exception:
            return 0
