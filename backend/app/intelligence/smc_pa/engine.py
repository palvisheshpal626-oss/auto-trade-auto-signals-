"""M05 Price Action & M06 Smart Money Concepts (SMC) Engine Coordinator."""

from datetime import UTC, datetime
from typing import Any

from app.intelligence.chart_ta.engine import ChartAnalysisEngine
from app.intelligence.chart_ta.models import TrendDirection
from app.intelligence.smc_pa.liquidity_sessions import (
    InducementDetector,
    LiquidityEngine,
    PremiumDiscountEngine,
    SessionRangeEngine,
)
from app.intelligence.smc_pa.models import (
    MitigationState,
    SMCZone,
    StructureTier,
)
from app.intelligence.smc_pa.swings_structure import (
    FractalSwingDetector,
    StructureStateMachine,
)
from app.intelligence.smc_pa.zones import (
    DisplacementDetector,
    FVGEngine,
    OrderBlockEngine,
)
from app.market_data.engine import MarketDataEngine
from app.market_data.models import NormalizedCandle
from app.persistence.redis_store import RedisStore

KEY_SMC_ZONES_PREFIX = "aits:smc:zones:"
KEY_SMC_OVERVIEW_PREFIX = "aits:smc:overview:"


class SMCEngine:
    """Centralized M05 + M06 engine consuming M01 candles and M03 ATR."""

    def __init__(
        self,
        market_data: MarketDataEngine,
        chart_ta: ChartAnalysisEngine,
        redis: RedisStore,
    ) -> None:
        self.market_data = market_data
        self.chart_ta = chart_ta
        self.redis = redis
        self.swings = FractalSwingDetector()
        self.structure = StructureStateMachine()
        self.displacement = DisplacementDetector(chart_ta.indicators)
        self.order_blocks = OrderBlockEngine()
        self.fvg = FVGEngine()
        self.liquidity = LiquidityEngine()
        self.inducement = InducementDetector()
        self.premium_discount = PremiumDiscountEngine()
        self.sessions = SessionRangeEngine()

    def get_candles(
        self, symbol: str, timeframe: str = "M15", count: int = 250
    ) -> list[NormalizedCandle]:
        res = self.market_data.fetch_candles(symbol, timeframe.upper(), count=count)
        return res.get("valid_candles", [])

    async def analyze(
        self,
        symbol: str,
        timeframe: str = "M15",
        candles: list[NormalizedCandle] | None = None,
        count: int = 250,
    ) -> dict[str, Any]:
        """Run full M05 + M06 analysis on closed candles and cache active zones in Redis."""
        tf = timeframe.upper()
        bars = candles if candles is not None else self.get_candles(symbol, tf, count=count)
        if not bars:
            return {
                "symbol": symbol,
                "timeframe": tf,
                "bars_count": 0,
                "external_trend": TrendDirection.NEUTRAL.value,
                "internal_trend": TrendDirection.NEUTRAL.value,
                "external_swings": [],
                "internal_swings": [],
                "bos": [],
                "choch": [],
                "mss": [],
                "order_blocks": [],
                "breaker_blocks": [],
                "mitigation_blocks": [],
                "fvg": [],
                "ifvg": [],
                "liquidity_pools": [],
                "sweeps": [],
                "inducement": [],
                "displacement": [],
                "premium_discount": None,
                "session_ranges": [],
                "zones": [],
                "calculated_at_utc": datetime.now(UTC).isoformat(),
            }

        disp_events = self.displacement.detect(bars)
        disp_indices = {d.candle_index for d in disp_events}

        ext_swings = self.swings.detect(bars, tier=StructureTier.EXTERNAL, left=5, right=5)
        int_swings = self.swings.detect(bars, tier=StructureTier.INTERNAL, left=2, right=2)

        ext_struct = self.structure.analyze(
            bars, ext_swings, tier=StructureTier.EXTERNAL, displacement_indices=disp_indices
        )
        int_struct = self.structure.analyze(
            bars, int_swings, tier=StructureTier.INTERNAL, displacement_indices=disp_indices
        )

        ext_obs, ext_brk, ext_mit = self.order_blocks.detect_order_blocks(
            bars,
            ext_struct["events"],
            tier=StructureTier.EXTERNAL,  # type: ignore[arg-type]
        )
        int_obs, int_brk, int_mit = self.order_blocks.detect_order_blocks(
            bars,
            int_struct["events"],
            tier=StructureTier.INTERNAL,  # type: ignore[arg-type]
        )

        fvgs, ifvgs = self.fvg.detect(bars)
        pools = self.liquidity.map_pools(bars, ext_swings + int_swings)
        pools, sweeps = self.liquidity.detect_sweeps(bars, pools, displacement_indices=disp_indices)
        inducement = self.inducement.detect(int_swings, sweeps)
        prem_disc = self.premium_discount.calculate(bars, ext_swings, tier=StructureTier.EXTERNAL)
        sess_ranges = self.sessions.compute_sessions(bars)

        all_obs = ext_obs + int_obs
        all_brk = ext_brk + int_brk
        all_mit = ext_mit + int_mit
        all_zones: list[SMCZone] = all_obs + all_brk + all_mit + fvgs + ifvgs

        all_bos = ext_struct["bos"] + int_struct["bos"]  # type: ignore[operator]
        all_choch = ext_struct["choch"] + int_struct["choch"]  # type: ignore[operator]
        all_mss = ext_struct["mss"] + int_struct["mss"]  # type: ignore[operator]

        result = {
            "symbol": symbol,
            "timeframe": tf,
            "bars_count": len(bars),
            "external_trend": ext_struct["trend"].value,  # type: ignore[attr-defined]
            "internal_trend": int_struct["trend"].value,  # type: ignore[attr-defined]
            "external_swings": [s.model_dump(mode="json") for s in ext_swings],
            "internal_swings": [s.model_dump(mode="json") for s in int_swings],
            "bos": [e.model_dump(mode="json") for e in all_bos],
            "choch": [e.model_dump(mode="json") for e in all_choch],
            "mss": [e.model_dump(mode="json") for e in all_mss],
            "order_blocks": [z.model_dump(mode="json") for z in all_obs],
            "breaker_blocks": [z.model_dump(mode="json") for z in all_brk],
            "mitigation_blocks": [z.model_dump(mode="json") for z in all_mit],
            "fvg": [z.model_dump(mode="json") for z in fvgs],
            "ifvg": [z.model_dump(mode="json") for z in ifvgs],
            "liquidity_pools": [p.model_dump(mode="json") for p in pools],
            "sweeps": [sw.model_dump(mode="json") for sw in sweeps],
            "inducement": [idm.model_dump(mode="json") for idm in inducement],
            "displacement": [d.model_dump(mode="json") for d in disp_events],
            "premium_discount": prem_disc.model_dump(mode="json") if prem_disc else None,
            "session_ranges": [sr.model_dump(mode="json") for sr in sess_ranges],
            "zones": [z.model_dump(mode="json") for z in all_zones],
            "calculated_at_utc": datetime.now(UTC).isoformat(),
        }

        active_zones = [
            z.model_dump(mode="json")
            for z in all_zones
            if z.mitigation_state != MitigationState.INVALIDATED
        ]
        await self.redis.set_json(
            f"{KEY_SMC_ZONES_PREFIX}{symbol}:{tf}", active_zones, ttl_seconds=300
        )
        await self.redis.set_json(
            f"{KEY_SMC_OVERVIEW_PREFIX}{symbol}:{tf}",
            {
                "symbol": symbol,
                "timeframe": tf,
                "external_trend": result["external_trend"],
                "internal_trend": result["internal_trend"],
                "active_zones_count": len(active_zones),
                "calculated_at_utc": result["calculated_at_utc"],
            },
            ttl_seconds=300,
        )
        return result

    async def multi_timeframe_confluence(
        self,
        symbol: str,
        timeframes: list[str] | None = None,
        count: int = 200,
    ) -> dict[str, Any]:
        """Evaluate MTF SMC structure, zones, and Premium/Discount alignment."""
        tfs = timeframes or ["D1", "H4", "H1", "M15"]
        breakdown: list[dict[str, Any]] = []
        bull_count = 0
        bear_count = 0

        for tf in tfs:
            bars = self.get_candles(symbol, tf, count=count)
            if len(bars) < 20:
                breakdown.append({"timeframe": tf, "available": False, "bars": len(bars)})
                continue
            res = await self.analyze(symbol, tf, candles=bars)
            ext = res["external_trend"]
            if ext == TrendDirection.BULLISH.value:
                bull_count += 1
            elif ext == TrendDirection.BEARISH.value:
                bear_count += 1
            breakdown.append(
                {
                    "timeframe": tf,
                    "available": True,
                    "bars": len(bars),
                    "external_trend": ext,
                    "internal_trend": res["internal_trend"],
                    "active_order_blocks": sum(
                        1 for z in res["order_blocks"] if z["mitigation_state"] != "INVALIDATED"
                    ),
                    "active_fvgs": sum(
                        1 for z in res["fvg"] if z["mitigation_state"] != "INVALIDATED"
                    ),
                    "dealing_zone": (
                        res["premium_discount"]["current_zone"]
                        if res["premium_discount"]
                        else "UNKNOWN"
                    ),
                }
            )

        return {
            "symbol": symbol,
            "timeframes": tfs,
            "conflicting": (bull_count > 0 and bear_count > 0),
            "dominant_structure": (
                "BULLISH"
                if bull_count > bear_count
                else ("BEARISH" if bear_count > bull_count else "NEUTRAL")
            ),
            "breakdown": breakdown,
            "calculated_at_utc": datetime.now(UTC).isoformat(),
        }
