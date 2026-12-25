"""Central M12 Strategy Registry with Configuration Versioning & Validation."""

from typing import Any

from app.strategies.base import BaseStrategy
from app.strategies.models import (
    StrategyCategory,
    StrategyConfigUpdate,
    StrategyMetadata,
    StrategyValidationStatus,
)


class StrategyRegistry:
    """Manages registration, discovery, configuration, and lifecycle of M12 strategies."""

    def __init__(self) -> None:
        self._strategies: dict[str, BaseStrategy] = {}

    def register(self, strategy: BaseStrategy) -> None:
        sid = strategy.strategy_id
        if sid in self._strategies:
            raise ValueError(f"Duplicate strategy registration attempted: {sid}")
        if not sid.startswith("TF_") and strategy.metadata.implementation_type == "DISTINCT":
            strategy.metadata.implementation_type = "SHARED_TEMPLATE"
        strategy.initialize()
        self._strategies[sid] = strategy

    def get(self, strategy_id: str) -> BaseStrategy | None:
        return self._strategies.get(strategy_id)

    def list_all(
        self,
        category: StrategyCategory | None = None,
        enabled_only: bool = False,
        search: str | None = None,
    ) -> list[StrategyMetadata]:
        out: list[StrategyMetadata] = []
        q = search.strip().lower() if search else ""
        for strat in self._strategies.values():
            m = strat.metadata
            if category and m.category != category:
                continue
            if enabled_only and not m.enabled:
                continue
            if (
                q
                and q not in m.strategy_name.lower()
                and q not in m.strategy_id.lower()
                and q not in m.description.lower()
            ):
                continue
            out.append(m)
        return out

    def list_strategies(self, enabled_only: bool = False) -> list[BaseStrategy]:
        if not enabled_only:
            return list(self._strategies.values())
        return [s for s in self._strategies.values() if s.metadata.enabled]

    def set_enabled(self, strategy_id: str, enabled: bool) -> StrategyMetadata | None:
        strat = self._strategies.get(strategy_id)
        if not strat:
            return None
        strat.metadata.enabled = enabled
        if not enabled:
            strat.metadata.strategy_status = StrategyValidationStatus.DISABLED
        else:
            strat.metadata.strategy_status = StrategyValidationStatus.IMPLEMENTED
        strat.metadata.config_version += 1
        return strat.metadata

    def update_configuration(
        self, strategy_id: str, update: StrategyConfigUpdate
    ) -> StrategyMetadata | None:
        strat = self._strategies.get(strategy_id)
        if not strat:
            return None
        m = strat.metadata
        if update.restore_defaults:
            m.parameters = dict(m.default_parameters)
        elif update.parameters is not None:
            for k, v in update.parameters.items():
                if isinstance(v, (int, float)) and v <= 0 and "mult" in k:
                    raise ValueError(f"Invalid positive multiplier parameter {k}={v}")
            m.parameters.update(update.parameters)

        if update.enabled is not None:
            self.set_enabled(strategy_id, update.enabled)
        if update.supported_symbols is not None:
            m.supported_symbols = list(update.supported_symbols)
        if update.supported_timeframes is not None:
            m.supported_timeframes = list(update.supported_timeframes)
        if update.supported_market_regimes is not None:
            m.supported_market_regimes = list(update.supported_market_regimes)

        m.config_version += 1
        return m

    def overview(self) -> dict[str, Any]:
        metas = [s.metadata for s in self._strategies.values()]
        by_cat: dict[str, int] = {}
        for c in StrategyCategory:
            by_cat[c.value] = sum(1 for m in metas if m.category == c)
        return {
            "total_registered": len(metas),
            "total_categories": len(StrategyCategory),
            "category_counts": by_cat,
            "enabled_count": sum(1 for m in metas if m.enabled),
            "disabled_count": sum(1 for m in metas if not m.enabled),
            "untested_count": sum(
                1 for m in metas if m.validation_status == StrategyValidationStatus.UNTESTED
            ),
            "validated_count": sum(
                1
                for m in metas
                if m.validation_status == StrategyValidationStatus.OUT_OF_SAMPLE_VALIDATED
            ),
            "paper_trading_count": sum(
                1 for m in metas if m.validation_status == StrategyValidationStatus.PAPER_TRADING
            ),
            "live_approved_count": sum(1 for m in metas if m.live_eligible),
            "distinct_count": sum(1 for m in metas if m.implementation_type == "DISTINCT"),
            "templated_count": sum(1 for m in metas if m.implementation_type == "SHARED_TEMPLATE"),
        }

    def leaderboard(self, category: StrategyCategory | None = None) -> list[dict[str, Any]]:
        """Rank strategies using real available metrics (never fabricated)."""
        metas = self.list_all(category=category)
        rows = []
        for m in metas:
            rows.append(
                {
                    "strategy_id": m.strategy_id,
                    "strategy_name": m.strategy_name,
                    "category": m.category.value,
                    "validation_status": m.validation_status.value,
                    "implementation_type": m.implementation_type,
                    "live_eligible": m.live_eligible,
                    "metrics": m.metrics,
                    "note": (
                        "Metrics unavailable until M15 Backtest / Out-of-Sample validation runs."
                    )
                    if not m.metrics
                    else "Validated",
                }
            )
        return rows
