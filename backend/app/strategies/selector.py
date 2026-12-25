"""M13 Automatic Market-Regime Strategy Selector."""

from datetime import UTC, datetime

from app.ai_engine.models import MarketRegimeLabel
from app.strategies.models import (
    SelectorDecision,
    SelectorReport,
    StrategyCategory,
)
from app.strategies.registry import StrategyRegistry

REGIME_CATEGORY_ROUTING: dict[str, list[StrategyCategory]] = {
    MarketRegimeLabel.STRONG_UPTREND.value: [
        StrategyCategory.TREND_FOLLOWING,
        StrategyCategory.MOMENTUM,
        StrategyCategory.SMART_MONEY_CONCEPTS,
        StrategyCategory.FIBONACCI,
        StrategyCategory.VOLUME_ORDER_FLOW,
        StrategyCategory.AI_ML,
        StrategyCategory.HYBRID_COMBINATION,
    ],
    MarketRegimeLabel.WEAK_UPTREND.value: [
        StrategyCategory.TREND_FOLLOWING,
        StrategyCategory.FIBONACCI,
        StrategyCategory.REVERSAL,
        StrategyCategory.HYBRID_COMBINATION,
    ],
    MarketRegimeLabel.STRONG_DOWNTREND.value: [
        StrategyCategory.TREND_FOLLOWING,
        StrategyCategory.MOMENTUM,
        StrategyCategory.SMART_MONEY_CONCEPTS,
        StrategyCategory.FIBONACCI,
        StrategyCategory.VOLUME_ORDER_FLOW,
        StrategyCategory.AI_ML,
        StrategyCategory.HYBRID_COMBINATION,
    ],
    MarketRegimeLabel.WEAK_DOWNTREND.value: [
        StrategyCategory.TREND_FOLLOWING,
        StrategyCategory.FIBONACCI,
        StrategyCategory.REVERSAL,
        StrategyCategory.HYBRID_COMBINATION,
    ],
    MarketRegimeLabel.SIDEWAYS.value: [
        StrategyCategory.MEAN_REVERSION,
        StrategyCategory.QUANTITATIVE_STATISTICAL,
        StrategyCategory.REVERSAL,
        StrategyCategory.VOLATILITY_REGIME,
    ],
    MarketRegimeLabel.RANGE_BOUND.value: [
        StrategyCategory.MEAN_REVERSION,
        StrategyCategory.QUANTITATIVE_STATISTICAL,
        StrategyCategory.REVERSAL,
    ],
    MarketRegimeLabel.HIGH_VOLATILITY.value: [
        StrategyCategory.VOLATILITY_REGIME,
        StrategyCategory.BREAKOUT,
        StrategyCategory.MOMENTUM,
        StrategyCategory.NEWS_EVENT,
        StrategyCategory.SCALPING,
    ],
    MarketRegimeLabel.LOW_VOLATILITY.value: [
        StrategyCategory.MEAN_REVERSION,
        StrategyCategory.VOLATILITY_REGIME,
        StrategyCategory.QUANTITATIVE_STATISTICAL,
    ],
    MarketRegimeLabel.BREAKOUT.value: [
        StrategyCategory.BREAKOUT,
        StrategyCategory.MOMENTUM,
        StrategyCategory.VOLUME_ORDER_FLOW,
        StrategyCategory.SMART_MONEY_CONCEPTS,
        StrategyCategory.SCALPING,
        StrategyCategory.HYBRID_COMBINATION,
    ],
    MarketRegimeLabel.REVERSAL.value: [
        StrategyCategory.REVERSAL,
        StrategyCategory.SMART_MONEY_CONCEPTS,
        StrategyCategory.FIBONACCI,
        StrategyCategory.VOLUME_ORDER_FLOW,
        StrategyCategory.HYBRID_COMBINATION,
    ],
    MarketRegimeLabel.COMPRESSION.value: [
        StrategyCategory.VOLATILITY_REGIME,
        StrategyCategory.BREAKOUT,
        StrategyCategory.MEAN_REVERSION,
    ],
    MarketRegimeLabel.EXPANSION.value: [
        StrategyCategory.TREND_FOLLOWING,
        StrategyCategory.BREAKOUT,
        StrategyCategory.MOMENTUM,
        StrategyCategory.SMART_MONEY_CONCEPTS,
        StrategyCategory.VOLATILITY_REGIME,
        StrategyCategory.HYBRID_COMBINATION,
    ],
    MarketRegimeLabel.UNCERTAIN.value: [
        StrategyCategory.NEWS_EVENT,
        StrategyCategory.HYBRID_COMBINATION,
    ],
}


class RegimeStrategySelector:
    """Selects compatible M12 strategies based on M11 market regime & context."""

    def __init__(self, registry: StrategyRegistry) -> None:
        self.registry = registry

    def select(
        self,
        symbol: str,
        timeframe: str,
        regime: str,
        regime_probability: float,
        regime_confidence: float,
        volatility_regime: str = "NORMAL",
        macro_lockout_active: bool = False,
    ) -> SelectorReport:
        now = datetime.now(UTC)
        norm_regime = regime.upper() if regime else MarketRegimeLabel.UNCERTAIN.value
        compat_cats = REGIME_CATEGORY_ROUTING.get(
            norm_regime, REGIME_CATEGORY_ROUTING[MarketRegimeLabel.UNCERTAIN.value]
        )

        decisions: list[SelectorDecision] = []
        selected_cnt = 0
        rejected_cnt = 0

        for strat in self.registry.list_strategies(enabled_only=False):
            m = strat.metadata
            if not m.enabled:
                rejected_cnt += 1
                decisions.append(
                    SelectorDecision(
                        strategy_id=m.strategy_id,
                        strategy_name=m.strategy_name,
                        category=m.category,
                        selected=False,
                        suitability_score=0.0,
                        regime_compatible=False,
                        validation_status=m.validation_status,
                        live_eligible=m.live_eligible,
                        reason="Strategy is disabled.",
                    )
                )
                continue

            if timeframe.upper() not in m.supported_timeframes:
                rejected_cnt += 1
                decisions.append(
                    SelectorDecision(
                        strategy_id=m.strategy_id,
                        strategy_name=m.strategy_name,
                        category=m.category,
                        selected=False,
                        suitability_score=0.0,
                        regime_compatible=False,
                        validation_status=m.validation_status,
                        live_eligible=m.live_eligible,
                        reason=f"Timeframe {timeframe} not in supported_timeframes.",
                    )
                )
                continue

            regime_ok = (m.category in compat_cats) or (norm_regime in m.supported_market_regimes)
            if norm_regime == MarketRegimeLabel.UNCERTAIN.value and m.category not in compat_cats:
                regime_ok = False

            if macro_lockout_active and m.category == StrategyCategory.SCALPING:
                rejected_cnt += 1
                decisions.append(
                    SelectorDecision(
                        strategy_id=m.strategy_id,
                        strategy_name=m.strategy_name,
                        category=m.category,
                        selected=False,
                        suitability_score=0.0,
                        regime_compatible=regime_ok,
                        validation_status=m.validation_status,
                        live_eligible=m.live_eligible,
                        reason="Scalping suspended during M10 macro event lockout.",
                    )
                )
                continue

            if not regime_ok:
                rejected_cnt += 1
                decisions.append(
                    SelectorDecision(
                        strategy_id=m.strategy_id,
                        strategy_name=m.strategy_name,
                        category=m.category,
                        selected=False,
                        suitability_score=0.1,
                        regime_compatible=False,
                        validation_status=m.validation_status,
                        live_eligible=m.live_eligible,
                        reason=(
                            f"Category {m.category.value} incompatible with regime {norm_regime}."
                        ),
                    )
                )
                continue

            oos_bonus = (
                0.2
                if m.metrics.get("expectancy", 0.0) and float(m.metrics["expectancy"] or 0.0) > 0
                else 0.0
            )
            suitability = round(
                min(1.0, 0.45 + 0.35 * max(regime_probability, regime_confidence) + oos_bonus), 4
            )
            selected_cnt += 1
            decisions.append(
                SelectorDecision(
                    strategy_id=m.strategy_id,
                    strategy_name=m.strategy_name,
                    category=m.category,
                    selected=True,
                    suitability_score=suitability,
                    regime_compatible=True,
                    validation_status=m.validation_status,
                    live_eligible=m.live_eligible,
                    reason=(
                        f"Compatible with {norm_regime} "
                        f"(prob={regime_probability:.2f}, vol={volatility_regime})."
                    ),
                )
            )

        decisions.sort(key=lambda d: (d.selected, d.suitability_score), reverse=True)
        return SelectorReport(
            symbol=symbol,
            timeframe=timeframe,
            timestamp_utc=now,
            current_regime=norm_regime,
            regime_probability=round(regime_probability, 4),
            regime_confidence=round(regime_confidence, 4),
            volatility_regime=volatility_regime,
            compatible_categories=compat_cats,
            selected_count=selected_cnt,
            rejected_count=rejected_cnt,
            decisions=decisions,
        )
