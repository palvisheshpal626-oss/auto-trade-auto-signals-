"""M07 Buyer/Seller Intelligence & M08 Advanced Order Flow Engine Coordinator."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from app.intelligence.chart_ta.engine import ChartAnalysisEngine
from app.intelligence.order_flow.aggressor_delta import (
    CVDEngine,
    TickAggressorClassifier,
    VolumeDeltaEngine,
)
from app.intelligence.order_flow.dom_analyzer import DOMOrderFlowAnalyzer
from app.intelligence.order_flow.models import (
    DataProvenance,
    OrderFlowSummary,
)
from app.intelligence.order_flow.profile_footprint import (
    AbsorptionDetector,
    DeltaDivergenceDetector,
    FootprintEngine,
    VolumeProfileEngine,
)
from app.intelligence.smc_pa.engine import SMCEngine
from app.market_data.engine import MarketDataEngine
from app.market_data.models import NormalizedCandle, NormalizedDOM, NormalizedTick
from app.persistence.redis_store import RedisStore

KEY_OF_SUMMARY_PREFIX = "aits:orderflow:summary:"
KEY_OF_FOOTPRINT_PREFIX = "aits:orderflow:footprint:"


class OrderFlowEngine:
    """Centralized M07 + M08 engine consuming M01 ticks/candles/DOM and M03 ATR."""

    def __init__(
        self,
        market_data: MarketDataEngine,
        chart_ta: ChartAnalysisEngine,
        smc: SMCEngine,
        redis: RedisStore,
    ) -> None:
        self.market_data = market_data
        self.chart_ta = chart_ta
        self.smc = smc
        self.redis = redis
        self.classifier = TickAggressorClassifier()
        self.delta_engine = VolumeDeltaEngine()
        self.cvd_engine = CVDEngine()
        self.profile_engine = VolumeProfileEngine()
        self.footprint_engine = FootprintEngine()
        self.absorption = AbsorptionDetector(chart_ta.indicators)
        self.divergence = DeltaDivergenceDetector()
        self.dom_analyzer = DOMOrderFlowAnalyzer(market_data.dom)

    async def analyze(
        self,
        symbol: str,
        timeframe: str = "M15",
        candles: list[NormalizedCandle] | None = None,
        ticks: list[NormalizedTick] | None = None,
        dom_snapshot: NormalizedDOM | None = None,
        count: int = 120,
        cvd_mode: str = "ROLLING",
        profile_type: str = "FIXED_RANGE",
    ) -> dict[str, Any]:
        """Run full M07 + M08 analysis and cache results in Redis."""
        tf = timeframe.upper()
        now = datetime.now(UTC)

        bars = (
            candles
            if candles is not None
            else self.market_data.fetch_candles(symbol, tf, count=count).get("valid_candles", [])
        )
        if ticks is not None:
            raw_ticks = ticks
        else:
            raw_ticks, _ = self.market_data.fetch_historical_ticks(
                symbol, date_from=now - timedelta(hours=2), count=500
            )

        classified = self.classifier.classify_batch(raw_ticks)
        flow, delta = self.delta_engine.from_classified_ticks(symbol, classified, timeframe=tf)
        cvd = self.cvd_engine.compute(symbol, bars, mode=cvd_mode)
        vp = self.profile_engine.build(symbol, bars, profile_type=profile_type)

        footprints = [self.footprint_engine.build_bar(symbol, b) for b in bars[-10:]]
        all_imbalances = [imb for fp in footprints for imb in fp.imbalances]
        abs_events = self.absorption.detect(symbol, bars)
        div_events = self.divergence.detect(symbol, bars)
        dom_res = self.dom_analyzer.analyze(symbol, snapshot=dom_snapshot)
        dom_imb = dom_res["imbalance"]

        missing: list[str] = []
        if not raw_ticks:
            missing.append(
                "No historical ticks returned by broker; candle-level delta approximation used."
            )
        if not dom_imb.available:  # type: ignore[attr-defined]
            missing.append(f"Broker DOM unavailable for {symbol}.")

        overall_prov = (
            DataProvenance.BROKER_DOM
            if dom_imb.available  # type: ignore[attr-defined]
            else (flow.data_provenance if raw_ticks else DataProvenance.ESTIMATED_TICK_FLOW)
        )

        summary = OrderFlowSummary(
            summary_id=f"OFS-{uuid4().hex[:8]}",
            symbol=symbol,
            timeframe=tf,
            event_timestamp_utc=bars[-1].timestamp_utc if bars else now,
            calculation_timestamp_utc=now,
            aggressor_flow=flow,
            volume_delta=delta,
            cvd=cvd,
            volume_profile=vp,
            dom_imbalance=dom_imb,  # type: ignore[arg-type]
            absorption_count=len(abs_events),
            divergence_count=len(div_events),
            data_provenance=overall_prov,
            missing_information=missing,
        )

        payload = {
            "summary": summary.model_dump(mode="json"),
            "classified_ticks_count": len(classified),
            "classified_ticks_sample": [t.model_dump(mode="json") for t in classified[-20:]],
            "footprints": [fp.model_dump(mode="json") for fp in footprints],
            "imbalances": [imb.model_dump(mode="json") for imb in all_imbalances],
            "absorption": [a.model_dump(mode="json") for a in abs_events],
            "divergence": [d.model_dump(mode="json") for d in div_events],
            "dom": dom_res["dom_snapshot"].model_dump(mode="json"),  # type: ignore[attr-defined]
            "dom_imbalance": dom_imb.model_dump(mode="json"),  # type: ignore[attr-defined]
            "liquidity_walls": [w.model_dump(mode="json") for w in dom_res["liquidity_walls"]],  # type: ignore[attr-defined]
            "dom_sweeps": [s.model_dump(mode="json") for s in dom_res["dom_sweeps"]],  # type: ignore[attr-defined]
            "spoofing_heuristics": [
                sp.model_dump(mode="json")
                for sp in dom_res["spoofing_heuristics"]  # type: ignore[attr-defined]
            ],
        }

        await self.redis.set_json(
            f"{KEY_OF_SUMMARY_PREFIX}{symbol}:{tf}",
            summary.model_dump(mode="json"),
            ttl_seconds=120,
        )
        await self.redis.set_json(
            f"{KEY_OF_FOOTPRINT_PREFIX}{symbol}:{tf}",
            payload["footprints"],
            ttl_seconds=120,
        )
        return payload

    async def multi_timeframe_confluence(
        self,
        symbol: str,
        timeframes: list[str] | None = None,
        count: int = 120,
    ) -> dict[str, Any]:
        tfs = timeframes or ["H4", "H1", "M15", "M5"]
        breakdown: list[dict[str, Any]] = []
        for tf in tfs:
            bars = self.market_data.fetch_candles(symbol, tf, count=count).get("valid_candles", [])
            if len(bars) < 20:
                breakdown.append({"timeframe": tf, "available": False, "bars": len(bars)})
                continue
            cvd = self.cvd_engine.compute(symbol, bars)
            vp = self.profile_engine.build(symbol, bars)
            smc_res = await self.smc.analyze(symbol, tf, candles=bars)
            breakdown.append(
                {
                    "timeframe": tf,
                    "available": True,
                    "bars": len(bars),
                    "cvd": cvd.current_cvd,
                    "price_cvd_relationship": cvd.price_cvd_relationship,
                    "poc": vp.poc,
                    "vah": vp.vah,
                    "val": vp.val,
                    "smc_external_trend": smc_res["external_trend"],
                    "provenance": DataProvenance.ESTIMATED_TICK_FLOW.value,
                }
            )
        return {
            "symbol": symbol,
            "timeframes": tfs,
            "breakdown": breakdown,
            "calculated_at_utc": datetime.now(UTC).isoformat(),
        }
