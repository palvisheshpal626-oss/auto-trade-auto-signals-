"""Liquidity Pools, Sweeps, Inducement, Premium/Discount & DST-Aware Sessions (M05 + M06)."""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.intelligence.chart_ta.models import TrendDirection
from app.intelligence.smc_pa.models import (
    ConfirmationState,
    DealingRange,
    InducementEvent,
    LiquidityPool,
    LiquiditySweepEvent,
    SessionRange,
    StructureTier,
    SwingPoint,
    SwingType,
)
from app.market_data.models import NormalizedCandle

SESSION_ZONES = {
    "ASIAN": (ZoneInfo("Asia/Tokyo"), 9, 15),  # 09:00-15:00 JST (00:00-06:00 UTC)
    "LONDON": (ZoneInfo("Europe/London"), 8, 16),  # 08:00-16:00 London (DST aware)
    "NEW_YORK": (ZoneInfo("America/New_York"), 8, 17),  # 08:00-17:00 NY (DST aware)
}


class LiquidityEngine:
    """Maps price-derived liquidity pools and detects liquidity sweeps."""

    def map_pools(
        self,
        candles: list[NormalizedCandle],
        swings: list[SwingPoint],
        eq_tolerance_pct: float = 0.001,
    ) -> list[LiquidityPool]:
        if not candles:
            return []
        sym = candles[0].broker_symbol
        tf = candles[0].timeframe
        pools: list[LiquidityPool] = []

        confirmed = [s for s in swings if s.confirmation_state == ConfirmationState.CONFIRMED]
        highs = [s for s in confirmed if s.swing_type == SwingType.HIGH]
        lows = [s for s in confirmed if s.swing_type == SwingType.LOW]

        # Equal Highs & Equal Lows
        for i in range(1, len(highs)):
            if (
                abs(highs[i].price - highs[i - 1].price) / max(highs[i - 1].price, 1e-12)
                <= eq_tolerance_pct
            ):
                pools.append(
                    LiquidityPool(
                        pool_id=f"EQH-{highs[i].candle_index}",
                        symbol=sym,
                        timeframe=tf,
                        side="BUY_SIDE",
                        pool_type="EQUAL_HIGHS",
                        price_level=round((highs[i].price + highs[i - 1].price) / 2.0, 6),
                        touch_count=2,
                        created_at_utc=highs[i].confirmation_timestamp_utc,
                    )
                )
        for i in range(1, len(lows)):
            if (
                abs(lows[i].price - lows[i - 1].price) / max(lows[i - 1].price, 1e-12)
                <= eq_tolerance_pct
            ):
                pools.append(
                    LiquidityPool(
                        pool_id=f"EQL-{lows[i].candle_index}",
                        symbol=sym,
                        timeframe=tf,
                        side="SELL_SIDE",
                        pool_type="EQUAL_LOWS",
                        price_level=round((lows[i].price + lows[i - 1].price) / 2.0, 6),
                        touch_count=2,
                        created_at_utc=lows[i].confirmation_timestamp_utc,
                    )
                )

        for s in highs[-5:]:
            pools.append(
                LiquidityPool(
                    pool_id=f"BSL-{s.swing_id}",
                    symbol=sym,
                    timeframe=tf,
                    side="BUY_SIDE",
                    pool_type="SWING",
                    price_level=s.price,
                    created_at_utc=s.confirmation_timestamp_utc,
                )
            )
        for s in lows[-5:]:
            pools.append(
                LiquidityPool(
                    pool_id=f"SSL-{s.swing_id}",
                    symbol=sym,
                    timeframe=tf,
                    side="SELL_SIDE",
                    pool_type="SWING",
                    price_level=s.price,
                    created_at_utc=s.confirmation_timestamp_utc,
                )
            )
        return pools

    def detect_sweeps(
        self,
        candles: list[NormalizedCandle],
        pools: list[LiquidityPool],
        displacement_indices: set[int] | None = None,
    ) -> tuple[list[LiquidityPool], list[LiquiditySweepEvent]]:
        """Detect sweeps where wick pierces pool and candle closes back inside."""
        if not candles or not pools:
            return pools, []

        disp = displacement_indices or set()
        sweeps: list[LiquiditySweepEvent] = []
        updated_pools: list[LiquidityPool] = []

        for pool in pools:
            swept_at: datetime | None = None
            status = pool.status
            for idx, c in enumerate(candles):
                if c.timestamp_utc <= pool.created_at_utc:
                    continue
                if pool.side == "BUY_SIDE" and c.high > pool.price_level:
                    if c.close < pool.price_level:
                        has_disp = (idx in disp) or ((idx + 1) in disp)
                        sw_status = "CONFIRMED_SWEEP" if has_disp else "SWEEP_NO_REVERSAL"
                        sweeps.append(
                            LiquiditySweepEvent(
                                sweep_id=f"SWEEP-{pool.pool_id}-{idx}",
                                symbol=pool.symbol,
                                timeframe=pool.timeframe,
                                side="BUY_SIDE_SWEEP",
                                liquidity_level=pool.price_level,
                                wick_extreme=c.high,
                                close_price=c.close,
                                event_timestamp_utc=c.timestamp_utc,
                                sweep_status=sw_status,
                                displacement_after=has_disp,
                                reason=(
                                    f"Wick {c.high:.5f} > {pool.price_level:.5f}, "
                                    f"closed below at {c.close:.5f}"
                                ),
                            )
                        )
                        status = "SWEPT"
                        swept_at = c.timestamp_utc
                        break
                    else:
                        status = "INVALIDATED"
                        break
                elif pool.side == "SELL_SIDE" and c.low < pool.price_level:
                    if c.close > pool.price_level:
                        has_disp = (idx in disp) or ((idx + 1) in disp)
                        sw_status = "CONFIRMED_SWEEP" if has_disp else "SWEEP_NO_REVERSAL"
                        sweeps.append(
                            LiquiditySweepEvent(
                                sweep_id=f"SWEEP-{pool.pool_id}-{idx}",
                                symbol=pool.symbol,
                                timeframe=pool.timeframe,
                                side="SELL_SIDE_SWEEP",
                                liquidity_level=pool.price_level,
                                wick_extreme=c.low,
                                close_price=c.close,
                                event_timestamp_utc=c.timestamp_utc,
                                sweep_status=sw_status,
                                displacement_after=has_disp,
                                reason=(
                                    f"Wick {c.low:.5f} < {pool.price_level:.5f}, "
                                    f"closed above at {c.close:.5f}"
                                ),
                            )
                        )
                        status = "SWEPT"
                        swept_at = c.timestamp_utc
                        break
                    else:
                        status = "INVALIDATED"
                        break
            updated_pools.append(
                pool.model_copy(update={"status": status, "swept_at_utc": swept_at})
            )

        return updated_pools, sweeps


class InducementDetector:
    """Identifies minor internal swing inducement targets."""

    def detect(
        self,
        internal_swings: list[SwingPoint],
        sweeps: list[LiquiditySweepEvent],
    ) -> list[InducementEvent]:
        events: list[InducementEvent] = []
        confirmed = [
            s for s in internal_swings if s.confirmation_state == ConfirmationState.CONFIRMED
        ]
        for s in confirmed[-4:]:
            swept = any(
                abs(sw.liquidity_level - s.price) / max(s.price, 1e-12) < 0.001 for sw in sweeps
            )
            events.append(
                InducementEvent(
                    inducement_id=f"IDM-{s.swing_id}",
                    symbol=s.symbol,
                    timeframe=s.timeframe,
                    level=s.price,
                    direction=TrendDirection.BEARISH
                    if s.swing_type == SwingType.HIGH
                    else TrendDirection.BULLISH,
                    event_timestamp_utc=s.confirmation_timestamp_utc,
                    confirmation_status="SWEPT" if swept else "POTENTIAL",
                )
            )
        return events


class PremiumDiscountEngine:
    """Computes Premium, Discount, and 50% Equilibrium from confirmed swings."""

    def calculate(
        self,
        candles: list[NormalizedCandle],
        swings: list[SwingPoint],
        tier: StructureTier = StructureTier.EXTERNAL,
    ) -> DealingRange | None:
        confirmed = [s for s in swings if s.confirmation_state == ConfirmationState.CONFIRMED]
        highs = [s for s in confirmed if s.swing_type == SwingType.HIGH]
        lows = [s for s in confirmed if s.swing_type == SwingType.LOW]
        if not candles or not highs or not lows:
            return None

        hi = highs[-1]
        lo = lows[-1]
        r_high = hi.price
        r_low = lo.price
        if r_high <= r_low:
            r_high = max(s.price for s in highs[-3:])
            r_low = min(s.price for s in lows[-3:])
        if r_high <= r_low:
            return None

        eq = round((r_high + r_low) / 2.0, 6)
        cur = candles[-1].close
        zone = "EQUILIBRIUM"
        if cur > eq:
            zone = "PREMIUM"
        elif cur < eq:
            zone = "DISCOUNT"

        span = r_high - r_low
        return DealingRange(
            symbol=candles[-1].broker_symbol,
            timeframe=candles[-1].timeframe,
            tier=tier,
            range_high=round(r_high, 6),
            range_low=round(r_low, 6),
            equilibrium=eq,
            current_price=round(cur, 6),
            current_zone=zone,
            subdivisions={
                "0.0%": round(r_low, 6),
                "23.6%": round(r_low + span * 0.236, 6),
                "50.0%": eq,
                "61.8%": round(r_low + span * 0.618, 6),
                "78.6%": round(r_low + span * 0.786, 6),
                "100.0%": round(r_high, 6),
            },
            invalidated=(cur > r_high or cur < r_low),
            anchor_description=(
                f"Confirmed swings {lo.swing_id} ({r_low:.5f}) to {hi.swing_id} ({r_high:.5f})"
            ),
        )


class SessionRangeEngine:
    """Computes Asian, London, and New York session ranges using DST-aware ZoneInfo."""

    def compute_sessions(self, candles: list[NormalizedCandle]) -> list[SessionRange]:
        if not candles:
            return []
        latest_date = candles[-1].timestamp_utc.date()
        ranges: list[SessionRange] = []

        for sess_name, (tz, start_hr, end_hr) in SESSION_ZONES.items():
            sess_bars: list[NormalizedCandle] = []
            for c in candles:
                local_dt = c.timestamp_utc.astimezone(tz)
                if local_dt.date() == latest_date and start_hr <= local_dt.hour < end_hr:
                    sess_bars.append(c)
            if not sess_bars:
                continue

            s_high = max(b.high for b in sess_bars)
            s_low = min(b.low for b in sess_bars)
            last_close = candles[-1].close
            brk = "INSIDE"
            if last_close > s_high:
                brk = "HIGH_BROKEN"
            elif last_close < s_low:
                brk = "LOW_BROKEN"

            ranges.append(
                SessionRange(
                    session_name=sess_name,
                    date_utc=latest_date.isoformat(),
                    start_utc=sess_bars[0].timestamp_utc,
                    end_utc=sess_bars[-1].timestamp_utc,
                    high=round(s_high, 6),
                    low=round(s_low, 6),
                    open_price=sess_bars[0].open,
                    close_price=sess_bars[-1].close,
                    range_size=round(s_high - s_low, 6),
                    breakout_status=brk,
                )
            )
        return ranges
