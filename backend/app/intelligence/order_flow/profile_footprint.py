"""Volume Profile, Footprint, Imbalances, Absorption & Delta Divergence (M07 + M08)."""

from datetime import UTC, datetime
from uuid import uuid4

import numpy as np

from app.intelligence.chart_ta.indicators import IndicatorEngine
from app.intelligence.chart_ta.models import TrendDirection
from app.intelligence.order_flow.aggressor_delta import CVDEngine
from app.intelligence.order_flow.models import (
    AbsorptionEvent,
    AggressorSide,
    ClassifiedTick,
    DataProvenance,
    DeltaDivergence,
    FootprintBar,
    FootprintImbalance,
    PriceLevelVolume,
    VolumeProfile,
)
from app.intelligence.smc_pa.models import ConfirmationState, StructureTier, SwingType
from app.intelligence.smc_pa.swings_structure import FractalSwingDetector
from app.market_data.models import NormalizedCandle


class VolumeProfileEngine:
    """Computes POC, VAH, VAL, HVN, and LVN using 70% Value Area expansion."""

    def build(
        self,
        symbol: str,
        candles: list[NormalizedCandle],
        profile_type: str = "FIXED_RANGE",
        bin_size: float | None = None,
        value_area_pct: float = 0.70,
    ) -> VolumeProfile:
        now = datetime.now(UTC)
        if not candles:
            return VolumeProfile(
                profile_id=f"VP-{uuid4().hex[:8]}",
                symbol=symbol,
                timeframe="UNKNOWN",
                profile_type=profile_type,
                event_timestamp_utc=now,
                calculation_timestamp_utc=now,
                data_provenance=DataProvenance.UNAVAILABLE,
                validity_status="UNAVAILABLE",
            )

        tf = candles[-1].timeframe
        lo_p = min(c.low for c in candles)
        hi_p = max(c.high for c in candles)
        span = max(hi_p - lo_p, 1e-6)
        b_size = bin_size if (bin_size is not None and bin_size > 0) else max(span / 24.0, 1e-5)

        bins: dict[float, PriceLevelVolume] = {}
        for c in candles:
            rng = max(c.high - c.low, 1e-12)
            buy_frac = (c.close - c.low) / rng
            vol = float(c.tick_volume)
            mid_bin = round(round(((c.high + c.low + c.close) / 3.0) / b_size) * b_size, 6)
            entry = bins.get(mid_bin)
            if entry is None:
                entry = PriceLevelVolume(price_level=mid_bin)
            b_v = vol * buy_frac
            s_v = vol * (1.0 - buy_frac)
            entry.buy_volume = round(entry.buy_volume + b_v, 4)
            entry.sell_volume = round(entry.sell_volume + s_v, 4)
            entry.total_volume = round(entry.total_volume + vol, 4)
            entry.delta = round(entry.buy_volume - entry.sell_volume, 4)
            bins[mid_bin] = entry

        levels = sorted(bins.values(), key=lambda x: x.price_level)
        total_vol = sum(x.total_volume for x in levels)
        if not levels or total_vol <= 0:
            return VolumeProfile(
                profile_id=f"VP-{uuid4().hex[:8]}",
                symbol=symbol,
                timeframe=tf,
                profile_type=profile_type,
                event_timestamp_utc=candles[-1].timestamp_utc,
                calculation_timestamp_utc=now,
                data_provenance=DataProvenance.ESTIMATED_TICK_FLOW,
                validity_status="INSUFFICIENT_VOLUME",
            )

        # POC = price level with maximum total volume
        poc_idx = max(range(len(levels)), key=lambda i: levels[i].total_volume)
        poc_price = levels[poc_idx].price_level

        # Standard 70% Value Area expansion around POC
        target_vol = total_vol * value_area_pct
        va_vol = levels[poc_idx].total_volume
        lo_i, hi_i = poc_idx, poc_idx
        levels[poc_idx].in_value_area = True

        while va_vol < target_vol and (lo_i > 0 or hi_i < len(levels) - 1):
            up_vol = levels[hi_i + 1].total_volume if hi_i + 1 < len(levels) else -1.0
            dn_vol = levels[lo_i - 1].total_volume if lo_i - 1 >= 0 else -1.0
            if up_vol >= dn_vol and hi_i + 1 < len(levels):
                hi_i += 1
                va_vol += levels[hi_i].total_volume
                levels[hi_i].in_value_area = True
            elif lo_i - 1 >= 0:
                lo_i -= 1
                va_vol += levels[lo_i].total_volume
                levels[lo_i].in_value_area = True
            else:
                break

        vols = np.array([x.total_volume for x in levels], dtype=np.float64)
        mean_v, std_v = float(np.mean(vols)), float(np.std(vols))
        hvn: list[float] = []
        lvn: list[float] = []
        for lv in levels:
            if lv.total_volume >= mean_v + std_v:
                lv.is_hvn = True
                hvn.append(lv.price_level)
            elif lv.total_volume <= max(0.0, mean_v - 0.5 * std_v):
                lv.is_lvn = True
                lvn.append(lv.price_level)

        return VolumeProfile(
            profile_id=f"VP-{uuid4().hex[:8]}",
            symbol=symbol,
            timeframe=tf,
            profile_type=profile_type,
            event_timestamp_utc=candles[-1].timestamp_utc,
            calculation_timestamp_utc=now,
            poc=poc_price,
            vah=levels[hi_i].price_level,
            val=levels[lo_i].price_level,
            total_volume=round(total_vol, 4),
            bin_size=round(b_size, 6),
            value_area_pct=value_area_pct,
            levels=levels,
            hvn_levels=hvn,
            lvn_levels=lvn,
            data_provenance=DataProvenance.ESTIMATED_TICK_FLOW,
        )


class FootprintEngine:
    """Builds Footprint bars and detects single & stacked imbalances."""

    def build_bar(
        self,
        symbol: str,
        candle: NormalizedCandle,
        classified_ticks: list[ClassifiedTick] | None = None,
        price_step: float = 0.0002,
        imbalance_ratio: float = 3.0,
        min_volume: float = 5.0,
        stacked_min_levels: int = 3,
    ) -> FootprintBar:
        now = datetime.now(UTC)
        step = max(price_step, 1e-5)
        levels_map: dict[float, PriceLevelVolume] = {}
        provenance = DataProvenance.ESTIMATED_TICK_FLOW

        if classified_ticks:
            if all(
                t.data_provenance == DataProvenance.EXCHANGE_TRADE_FLOW for t in classified_ticks
            ):
                provenance = DataProvenance.EXCHANGE_TRADE_FLOW
            for t in classified_ticks:
                px = t.trade_price or t.mid_price
                if px is None:
                    continue
                lvl = round(round(px / step) * step, 6)
                entry = levels_map.get(lvl) or PriceLevelVolume(price_level=lvl)
                vol = max(t.trade_volume, 1.0)
                if t.classification == AggressorSide.BUY:
                    entry.buy_volume += vol
                elif t.classification == AggressorSide.SELL:
                    entry.sell_volume += vol
                else:
                    entry.unclassified_volume += vol
                entry.total_volume = (
                    entry.buy_volume + entry.sell_volume + entry.unclassified_volume
                )
                entry.delta = entry.buy_volume - entry.sell_volume
                levels_map[lvl] = entry
        else:
            # Explicit candle-level approximation when tick stream is unavailable
            rng = max(candle.high - candle.low, 1e-12)
            buy_frac = (candle.close - candle.low) / rng
            mid_lvl = round(round(((candle.high + candle.low) / 2.0) / step) * step, 6)
            vol = float(candle.tick_volume)
            levels_map[mid_lvl] = PriceLevelVolume(
                price_level=mid_lvl,
                buy_volume=round(vol * buy_frac, 4),
                sell_volume=round(vol * (1.0 - buy_frac), 4),
                total_volume=vol,
                delta=round(vol * (2 * buy_frac - 1), 4),
            )

        sorted_levels = sorted(levels_map.values(), key=lambda x: x.price_level)
        imbalances: list[FootprintImbalance] = []

        for lv in sorted_levels:
            if lv.total_volume < min_volume:
                continue
            if lv.buy_volume >= max(lv.sell_volume, 1.0) * imbalance_ratio:
                imbalances.append(
                    FootprintImbalance(
                        imbalance_id=f"IMB-B-{uuid4().hex[:6]}",
                        symbol=symbol,
                        timeframe=candle.timeframe,
                        price_level=lv.price_level,
                        side="BUY_IMBALANCE",
                        buy_volume=lv.buy_volume,
                        sell_volume=lv.sell_volume,
                        delta=lv.delta,
                        imbalance_ratio=round(lv.buy_volume / max(lv.sell_volume, 1.0), 2),
                        event_timestamp_utc=candle.timestamp_utc,
                        calculation_timestamp_utc=now,
                        data_provenance=provenance,
                    )
                )
            elif lv.sell_volume >= max(lv.buy_volume, 1.0) * imbalance_ratio:
                imbalances.append(
                    FootprintImbalance(
                        imbalance_id=f"IMB-S-{uuid4().hex[:6]}",
                        symbol=symbol,
                        timeframe=candle.timeframe,
                        price_level=lv.price_level,
                        side="SELL_IMBALANCE",
                        buy_volume=lv.buy_volume,
                        sell_volume=lv.sell_volume,
                        delta=lv.delta,
                        imbalance_ratio=round(lv.sell_volume / max(lv.buy_volume, 1.0), 2),
                        event_timestamp_utc=candle.timestamp_utc,
                        calculation_timestamp_utc=now,
                        data_provenance=provenance,
                    )
                )

        # Mark stacked imbalances (consecutive levels on same side)
        stacked_count = 0
        run = 1
        for i in range(1, len(imbalances)):
            if imbalances[i].side == imbalances[i - 1].side:
                run += 1
                if run >= stacked_min_levels:
                    stacked_count += 1
                    for k in range(i - run + 1, i + 1):
                        imbalances[k].is_stacked = True
            else:
                run = 1

        return FootprintBar(
            footprint_id=f"FP-{symbol}-{uuid4().hex[:8]}",
            symbol=symbol,
            timeframe=candle.timeframe,
            event_timestamp_utc=candle.timestamp_utc,
            calculation_timestamp_utc=now,
            open=candle.open,
            high=candle.high,
            low=candle.low,
            close=candle.close,
            total_volume=round(sum(x.total_volume for x in sorted_levels), 4),
            net_delta=round(sum(x.delta for x in sorted_levels), 4),
            levels=sorted_levels,
            imbalances=imbalances,
            stacked_imbalance_count=stacked_count,
            data_provenance=provenance,
        )


class AbsorptionDetector:
    """Detects high aggressive volume with limited price progress vs M03 ATR."""

    def __init__(self, indicator_engine: IndicatorEngine) -> None:
        self.indicators = indicator_engine

    def detect(
        self,
        symbol: str,
        candles: list[NormalizedCandle],
        vol_multiplier: float = 1.5,
        max_atr_progress: float = 0.5,
    ) -> list[AbsorptionEvent]:
        if len(candles) < 20:
            return []
        now = datetime.now(UTC)
        atr_res = self.indicators.calculate(candles, "ATR", {"period": 14})
        atr_vals = atr_res.series.get("value", [])
        avg_vol = float(np.mean([c.tick_volume for c in candles]))
        events: list[AbsorptionEvent] = []

        for i, c in enumerate(candles):
            atr_v = atr_vals[i] if i < len(atr_vals) else None
            if atr_v is None or atr_v <= 0 or avg_vol <= 0:
                continue
            body = abs(c.close - c.open)
            if c.tick_volume >= avg_vol * vol_multiplier and body <= atr_v * max_atr_progress:
                rng = max(c.high - c.low, 1e-12)
                delta = round(c.tick_volume * ((c.close - c.low) / rng * 2.0 - 1.0), 4)
                direction = TrendDirection.BEARISH if delta > 0 else TrendDirection.BULLISH
                events.append(
                    AbsorptionEvent(
                        absorption_id=f"ABS-{i}",
                        symbol=symbol,
                        timeframe=c.timeframe,
                        price_level=c.close,
                        direction=direction,
                        relevant_volume=float(c.tick_volume),
                        delta=delta,
                        price_movement=round(body, 6),
                        status="POTENTIAL_ABSORPTION",
                        evidence=(
                            f"Vol {c.tick_volume} >= {vol_multiplier}x avg ({avg_vol:.1f}) "
                            f"with body {body:.5f} <= {max_atr_progress}x ATR"
                        ),
                        event_timestamp_utc=c.timestamp_utc,
                        calculation_timestamp_utc=now,
                    )
                )
        return events


class DeltaDivergenceDetector:
    """Detects Regular & Hidden Delta/CVD Divergence on confirmed M05 swings."""

    def detect(
        self,
        symbol: str,
        candles: list[NormalizedCandle],
    ) -> list[DeltaDivergence]:
        if len(candles) < 15:
            return []
        now = datetime.now(UTC)
        swings = [
            s
            for s in FractalSwingDetector().detect(
                candles, tier=StructureTier.INTERNAL, left=2, right=2
            )
            if s.confirmation_state == ConfirmationState.CONFIRMED
        ]
        cvd = CVDEngine().compute(symbol, candles, mode="ROLLING")
        if len(cvd.series) < len(candles):
            return []

        divergences: list[DeltaDivergence] = []
        lows = [s for s in swings if s.swing_type == SwingType.LOW]
        highs = [s for s in swings if s.swing_type == SwingType.HIGH]

        if len(lows) >= 2:
            l1, l2 = lows[-2], lows[-1]
            cvd1 = float(cvd.series[l1.candle_index]["cvd"])
            cvd2 = float(cvd.series[l2.candle_index]["cvd"])
            if l2.price < l1.price and cvd2 > cvd1:
                divergences.append(
                    DeltaDivergence(
                        divergence_id=f"DIV-BULL-{l2.candle_index}",
                        symbol=symbol,
                        timeframe=candles[-1].timeframe,
                        divergence_type="BULLISH_REGULAR",
                        price_swing_1=l1.price,
                        price_swing_2=l2.price,
                        cvd_swing_1=cvd1,
                        cvd_swing_2=cvd2,
                        event_timestamp_utc=l2.confirmation_timestamp_utc,
                        calculation_timestamp_utc=now,
                    )
                )

        if len(highs) >= 2:
            h1, h2 = highs[-2], highs[-1]
            cvd1 = float(cvd.series[h1.candle_index]["cvd"])
            cvd2 = float(cvd.series[h2.candle_index]["cvd"])
            if h2.price > h1.price and cvd2 < cvd1:
                divergences.append(
                    DeltaDivergence(
                        divergence_id=f"DIV-BEAR-{h2.candle_index}",
                        symbol=symbol,
                        timeframe=candles[-1].timeframe,
                        divergence_type="BEARISH_REGULAR",
                        price_swing_1=h1.price,
                        price_swing_2=h2.price,
                        cvd_swing_1=cvd1,
                        cvd_swing_2=cvd2,
                        event_timestamp_utc=h2.confirmation_timestamp_utc,
                        calculation_timestamp_utc=now,
                    )
                )
        return divergences
