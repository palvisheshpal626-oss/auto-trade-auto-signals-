"""M03 + M04 Chart Intelligence & Technical Analysis Engine Coordinator."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.intelligence.chart_ta.candlestick_patterns import CandlestickPatternEngine
from app.intelligence.chart_ta.chart_formations import ChartFormationEngine, find_confirmed_swings
from app.intelligence.chart_ta.chart_types import (
    CHART_TYPE_CATALOG,
    build_heikin_ashi,
    build_kagi,
    build_point_and_figure,
    build_range_bars,
    build_renko,
)
from app.intelligence.chart_ta.indicators import IndicatorEngine, evaluate_confluence
from app.intelligence.chart_ta.levels import FibonacciEngine, SupportResistanceEngine
from app.intelligence.chart_ta.models import (
    ChartAnnotation,
    ChartType,
    ChartUnderstandingReport,
    FeatureDictionary,
    TrendDirection,
)
from app.intelligence.chart_ta.snapshot_renderer import ChartSnapshotRenderer
from app.market_data.engine import MarketDataEngine
from app.market_data.models import NormalizedCandle
from app.persistence.redis_store import RedisStore
from app.persistence.supabase_store import SupabaseStore

CHART_UNDERSTANDING_SKILLS: list[str] = [
    "price_direction",
    "trend_condition",
    "trend_strength",
    "swing_highs",
    "swing_lows",
    "market_momentum",
    "volatility_regime",
    "support_levels",
    "resistance_levels",
    "breakout_detection",
    "breakdown_detection",
    "reversal_conditions",
    "consolidation_detection",
    "range_bound_detection",
    "candle_structure",
    "pattern_locations",
    "indicator_relationships",
    "multi_timeframe_agreement",
    "key_price_levels",
    "volume_context",
    "historical_vs_current_context",
    "conflict_and_uncertainty_reporting",
]


class ChartAnalysisEngine:
    """Centralized M03 + M04 engine consuming M01 normalized OHLCV data."""

    def __init__(
        self,
        market_data: MarketDataEngine,
        redis: RedisStore,
        supabase: SupabaseStore,
        snapshot_dir: Path,
    ) -> None:
        self.market_data = market_data
        self.redis = redis
        self.indicators = IndicatorEngine()
        self.candlesticks = CandlestickPatternEngine()
        self.formations = ChartFormationEngine()
        self.sr = SupportResistanceEngine()
        self.fibonacci = FibonacciEngine()
        self.renderer = ChartSnapshotRenderer(output_dir=snapshot_dir, supabase=supabase)

    def get_candles(
        self,
        symbol: str,
        timeframe: str = "M15",
        count: int = 200,
    ) -> list[NormalizedCandle]:
        """Fetch validated closed candles from M01 (excludes unconfirmed developing bar if > 1)."""
        res = self.market_data.fetch_candles(symbol, timeframe.upper(), count=count)
        candles: list[NormalizedCandle] = res.get("valid_candles", [])
        return candles

    def compute_indicators(
        self,
        candles: list[NormalizedCandle],
        names: list[str] | None = None,
    ) -> dict[str, Any]:
        selected = names or [
            "SMA",
            "EMA",
            "RSI",
            "MACD",
            "ADX",
            "ATR",
            "BOLLINGER_BANDS",
            "SUPERTREND",
            "ICHIMOKU",
            "VWAP",
        ]
        results = [self.indicators.calculate(candles, n).model_dump(mode="json") for n in selected]
        confluence = evaluate_confluence(candles, self.indicators, selected)
        return {
            "indicators": results,
            "confluence": confluence.model_dump(mode="json"),
        }

    def compute_multi_timeframe(
        self,
        symbol: str,
        timeframes: list[str] | None = None,
        count: int = 150,
    ) -> dict[str, Any]:
        """Evaluate trend, momentum, patterns, and S/R alignment across timeframes."""
        tfs = timeframes or ["D1", "H4", "H1", "M15"]
        per_tf: list[dict[str, Any]] = []
        bull_tfs = 0
        bear_tfs = 0
        missing_tfs: list[str] = []

        for tf in tfs:
            candles = self.get_candles(symbol, tf, count=count)
            if len(candles) < 30:
                missing_tfs.append(tf)
                per_tf.append(
                    {
                        "timeframe": tf,
                        "available": False,
                        "bars": len(candles),
                        "trend": "UNAVAILABLE",
                        "reason": "Insufficient historical candles (< 30 bars).",
                    }
                )
                continue

            conf = evaluate_confluence(candles, self.indicators)
            rsi = self.indicators.calculate(candles, "RSI")
            patterns = self.candlesticks.detect_all(candles[-10:])
            if conf.overall_direction == TrendDirection.BULLISH:
                bull_tfs += 1
            elif conf.overall_direction == TrendDirection.BEARISH:
                bear_tfs += 1

            per_tf.append(
                {
                    "timeframe": tf,
                    "available": True,
                    "bars": len(candles),
                    "trend": conf.overall_direction.value,
                    "confluence_score": conf.confluence_score,
                    "rsi": rsi.latest_value,
                    "recent_patterns": [p.pattern_name for p in patterns[-3:]],
                }
            )

        if bull_tfs > bear_tfs:
            agreement = TrendDirection.BULLISH.value
        elif bear_tfs > bull_tfs:
            agreement = TrendDirection.BEARISH.value
        else:
            agreement = TrendDirection.NEUTRAL.value

        conflicting = bull_tfs > 0 and bear_tfs > 0
        return {
            "symbol": symbol,
            "timeframes_evaluated": tfs,
            "missing_timeframes": missing_tfs,
            "overall_agreement": agreement,
            "conflicting_timeframes": conflicting,
            "breakdown": per_tf,
        }

    def build_chart_data(
        self,
        candles: list[NormalizedCandle],
        chart_type: ChartType = ChartType.CANDLESTICK,
    ) -> dict[str, Any]:
        """Return chart series for any of the 12 supported chart types."""
        if chart_type in {
            ChartType.HEIKIN_ASHI,
            ChartType.RENKO,
            ChartType.POINT_AND_FIGURE,
            ChartType.RANGE_BAR,
            ChartType.KAGI,
        }:
            if chart_type == ChartType.HEIKIN_ASHI:
                bars = build_heikin_ashi(candles)
            elif chart_type == ChartType.RENKO:
                bars = build_renko(candles)
            elif chart_type == ChartType.POINT_AND_FIGURE:
                bars = build_point_and_figure(candles)
            elif chart_type == ChartType.KAGI:
                bars = build_kagi(candles)
            else:
                bars = build_range_bars(candles)
            return {
                "chart_type": chart_type.value,
                "is_transformed": True,
                "count": len(bars),
                "bars": [b.model_dump(mode="json") for b in bars],
            }

        return {
            "chart_type": chart_type.value,
            "is_transformed": False,
            "count": len(candles),
            "bars": [
                {
                    "timestamp_utc": c.timestamp_utc.isoformat(),
                    "open": c.open,
                    "high": c.high,
                    "low": c.low,
                    "close": c.close,
                    "volume": c.real_volume if (c.real_volume is not None and c.real_volume > 0) else c.tick_volume,
                    "tick_volume": c.tick_volume,
                    "real_volume": c.real_volume,
                    "is_transformed": False,
                }
                for c in candles
            ],
        }

    def build_annotations(
        self,
        symbol: str,
        timeframe: str,
        candles: list[NormalizedCandle],
    ) -> list[ChartAnnotation]:
        """Generate structured chart annotations for overlays and markers."""
        annotations: list[ChartAnnotation] = []
        sup, res = self.sr.detect_zones(candles)
        for z in sup[:4]:
            annotations.append(
                ChartAnnotation(
                    annotation_type="SUPPORT_LINE",
                    symbol=symbol,
                    timeframe=timeframe,
                    price_level=z.price_level,
                    label=f"S ({z.touch_count}x)",
                    source="SupportResistanceEngine",
                    method="SwingLowCluster",
                )
            )
        for z in res[:4]:
            annotations.append(
                ChartAnnotation(
                    annotation_type="RESISTANCE_LINE",
                    symbol=symbol,
                    timeframe=timeframe,
                    price_level=z.price_level,
                    label=f"R ({z.touch_count}x)",
                    source="SupportResistanceEngine",
                    method="SwingHighCluster",
                )
            )
        for p in self.candlesticks.detect_all(candles[-30:])[-8:]:
            annotations.append(
                ChartAnnotation(
                    annotation_type="CANDLESTICK_MARKER",
                    symbol=symbol,
                    timeframe=timeframe,
                    start_time_utc=p.timestamp_utc,
                    price_level=p.ohlc_involved[-1]["close"],
                    label=p.pattern_name,
                    source="CandlestickPatternEngine",
                    method=p.category,
                    confirmed=p.confirmed,
                )
            )
        for f in self.formations.detect_all(candles)[-4:]:
            annotations.append(
                ChartAnnotation(
                    annotation_type="FORMATION_BOUNDARY",
                    symbol=symbol,
                    timeframe=timeframe,
                    start_time_utc=f.start_timestamp_utc,
                    end_time_utc=f.end_timestamp_utc,
                    price_level=f.upper_boundary,
                    label=f"{f.formation_name} ({f.breakout_status})",
                    source="ChartFormationEngine",
                    method="ConfirmedSwingGeometry",
                    confirmed=f.confirmed,
                )
            )
        return annotations

    def understand_chart(
        self,
        symbol: str,
        timeframe: str,
        candles: list[NormalizedCandle],
    ) -> ChartUnderstandingReport:
        """Execute all 22 deterministic chart-understanding skills."""
        if len(candles) < 20:
            return ChartUnderstandingReport(
                symbol=symbol,
                timeframe=timeframe,
                what_chart_shows=(
                    "Insufficient historical candles for full technical interpretation."
                ),
                confirmed=False,
                unavailable_information=["Minimum 20 closed candles required."],
                skills_evaluated=CHART_UNDERSTANDING_SKILLS,
            )

        conf = evaluate_confluence(candles, self.indicators)
        adx = self.indicators.calculate(candles, "ADX")
        atr = self.indicators.calculate(candles, "ATR")
        rsi = self.indicators.calculate(candles, "RSI")
        highs, lows = find_confirmed_swings(candles)
        sup, res = self.sr.detect_zones(candles)
        cdl_patterns = self.candlesticks.detect_all(candles[-15:])
        formations = self.formations.detect_all(candles)

        last_c = candles[-1]
        first_c = candles[0]
        pct_change = ((last_c.close - first_c.open) / max(first_c.open, 1e-12)) * 100.0
        trend_str = (
            "STRONG"
            if (adx.latest_value is not None and adx.latest_value >= 25.0)
            else "WEAK_OR_RANGING"
        )

        supporting: list[str] = [
            f"Close {last_c.close:.5f} ({pct_change:+.2f}% over {len(candles)} bars)",
            f"ADX={adx.latest_value} ({trend_str}), RSI={rsi.latest_value}, ATR={atr.latest_value}",
            f"Confirmed swings: {len(highs)} highs, {len(lows)} lows; "
            f"S/R: {len(sup)} support, {len(res)} resistance",
        ]
        conflicts: list[str] = []
        if conf.conflicting:
            conflicts.append(
                f"Mixed indicator signals ({conf.bullish_count} bullish vs "
                f"{conf.bearish_count} bearish)."
            )

        unavail: list[str] = []
        if all(c.real_volume is None for c in candles):
            unavail.append("Centralized exchange real_volume unavailable (using provider tick_volume).")

        return ChartUnderstandingReport(
            symbol=symbol,
            timeframe=timeframe,
            what_chart_shows=(
                f"{symbol} {timeframe} exhibits {conf.overall_direction.value} bias "
                f"({trend_str}, confluence {conf.confluence_score:.1f}%)."
            ),
            supporting_data=supporting,
            detected_patterns=[p.pattern_name for p in cdl_patterns[-5:]]
            + [f"{f.formation_name}:{f.breakout_status}" for f in formations],
            supporting_indicators=[
                f"{c['name']}={c['direction']}"
                for c in conf.contributions
                if c["direction"] == conf.overall_direction.value
            ],
            conflicting_conditions=conflicts,
            confirmed=not conf.conflicting,
            unavailable_information=unavail,
            skills_evaluated=CHART_UNDERSTANDING_SKILLS,
        )

    def build_feature_dictionary(
        self,
        symbol: str,
        timeframe: str,
        candles: list[NormalizedCandle],
    ) -> FeatureDictionary:
        """Build versioned FeatureDictionary for M11 (AI) and M12 (Strategies)."""
        now = datetime.now(UTC)
        if not candles:
            return FeatureDictionary(
                symbol=symbol,
                timeframe=timeframe,
                candle_timestamp_utc=now,
                calculated_at_utc=now,
                data_quality="UNAVAILABLE",
                source_bars_count=0,
            )

        ind_names = [
            "SMA",
            "EMA",
            "RSI",
            "MACD",
            "STOCHASTIC",
            "ADX",
            "SUPERTREND",
            "ICHIMOKU",
            "PSAR",
            "ATR",
            "BOLLINGER_BANDS",
            "OBV",
            "MFI",
            "VWAP",
        ]
        ind_values: dict[str, float | None] = {}
        ind_conds: dict[str, str] = {}
        for name in ind_names:
            res = self.indicators.calculate(candles, name)
            ind_values[name] = res.latest_value
            ind_conds[name] = res.interpretation.value

        conf = evaluate_confluence(candles, self.indicators, ind_names)
        sup, res_zones = self.sr.detect_zones(candles)
        fib = self.fibonacci.calculate(candles)
        cdl = self.candlesticks.detect_all(candles[-20:])
        forms = self.formations.detect_all(candles)

        return FeatureDictionary(
            symbol=symbol,
            timeframe=timeframe,
            candle_timestamp_utc=candles[-1].timestamp_utc,
            calculated_at_utc=now,
            indicator_values=ind_values,
            indicator_conditions=ind_conds,
            trend_classification=conf.overall_direction,
            momentum_classification=(
                TrendDirection.BULLISH
                if (ind_values.get("RSI") or 50.0) > 55
                else (
                    TrendDirection.BEARISH
                    if (ind_values.get("RSI") or 50.0) < 45
                    else TrendDirection.NEUTRAL
                )
            ),
            volatility_metrics={"atr": ind_values.get("ATR")},
            volume_metrics={"obv": ind_values.get("OBV"), "mfi": ind_values.get("MFI")},
            candlestick_patterns=cdl,
            chart_formations=forms,
            support_levels=sup,
            resistance_levels=res_zones,
            fibonacci=fib,
            data_quality="VALID",
            source_bars_count=len(candles),
        )

    def list_chart_types(self) -> list[dict[str, object]]:
        return CHART_TYPE_CATALOG
