"""Tick Aggressor Classifier, Volume Delta & CVD Engines (M07 + M08)."""

from datetime import UTC, datetime
from uuid import uuid4

import numpy as np

from app.intelligence.order_flow.models import (
    AggressorFlow,
    AggressorSide,
    ClassifiedTick,
    CumulativeVolumeDelta,
    DataProvenance,
    PressureState,
    VolumeDelta,
)
from app.market_data.models import DataValidityStatus, NormalizedCandle, NormalizedTick

# MT5 tick flags: TICK_FLAG_BUY = 32, TICK_FLAG_SELL = 64
MT5_FLAG_BUY = 32
MT5_FLAG_SELL = 64


class TickAggressorClassifier:
    """Classifies ticks into BUY, SELL, or UNKNOWN with explicit provenance."""

    def classify_batch(
        self,
        ticks: list[NormalizedTick],
        category: str = "FOREX",
    ) -> list[ClassifiedTick]:
        """Classify a chronological sequence of normalized ticks."""
        now = datetime.now(UTC)
        classified: list[ClassifiedTick] = []
        prev_mid: float | None = None
        seen_keys: set[tuple[int | None, float | None, float | None]] = set()

        for i, t in enumerate(ticks):
            ts = t.broker_timestamp_utc or t.local_receipt_utc
            # Skip invalid/stale ticks safely (preserve UNKNOWN if missing quotes)
            if t.validity_status in {
                DataValidityStatus.INVALID_PRICE,
                DataValidityStatus.INVALID_SPREAD,
                DataValidityStatus.OUT_OF_ORDER,
            }:
                continue

            dup_key = (t.broker_time_msc, t.bid, t.ask)
            if t.broker_time_msc is not None and dup_key in seen_keys:
                continue
            seen_keys.add(dup_key)

            vol = t.volume_real if (t.volume_real is not None and t.volume_real > 0) else t.volume
            side = AggressorSide.UNKNOWN
            method = "UNCLASSIFIABLE"
            provenance = DataProvenance.ESTIMATED_TICK_FLOW
            conf = 0.0

            # 1. Explicit MT5 trade-side flags when broker provides them
            if (t.flags & MT5_FLAG_BUY) and not (t.flags & MT5_FLAG_SELL) and t.last is not None:
                side = AggressorSide.BUY
                method = "EXCHANGE_TRADE_FLAG"
                provenance = DataProvenance.EXCHANGE_TRADE_FLOW
                conf = 0.95
            elif (t.flags & MT5_FLAG_SELL) and not (t.flags & MT5_FLAG_BUY) and t.last is not None:
                side = AggressorSide.SELL
                method = "EXCHANGE_TRADE_FLAG"
                provenance = DataProvenance.EXCHANGE_TRADE_FLOW
                conf = 0.95
            # 2. Quote-based trade price vs Bid/Ask
            elif t.last is not None and t.bid is not None and t.ask is not None and t.ask > t.bid:
                if t.last >= t.ask:
                    side = AggressorSide.BUY
                    method = "QUOTE_ASK_SIDE"
                    conf = 0.85
                elif t.last <= t.bid:
                    side = AggressorSide.SELL
                    method = "QUOTE_BID_SIDE"
                    conf = 0.85
                else:
                    mid = (t.bid + t.ask) / 2.0
                    if t.last > mid:
                        side = AggressorSide.BUY
                        method = "MID_PRICE_ABOVE"
                        conf = 0.65
                    elif t.last < mid:
                        side = AggressorSide.SELL
                        method = "MID_PRICE_BELOW"
                        conf = 0.65
            # 3. Tick-rule fallback via mid-price change
            elif t.mid_price is not None and prev_mid is not None:
                if t.mid_price > prev_mid:
                    side = AggressorSide.BUY
                    method = "TICK_RULE_UP"
                    conf = 0.55
                elif t.mid_price < prev_mid:
                    side = AggressorSide.SELL
                    method = "TICK_RULE_DOWN"
                    conf = 0.55
                else:
                    side = AggressorSide.UNKNOWN
                    method = "UNCHANGED_PRICE"
                    conf = 0.0

            if t.mid_price is not None:
                prev_mid = t.mid_price

            classified.append(
                ClassifiedTick(
                    tick_id=f"CT-{t.broker_symbol}-{i}",
                    symbol=t.broker_symbol,
                    instrument_category=category,
                    event_timestamp_utc=ts,
                    calculation_timestamp_utc=now,
                    bid=t.bid,
                    ask=t.ask,
                    mid_price=t.mid_price,
                    trade_price=t.last,
                    trade_volume=float(vol),
                    classification=side,
                    classification_method=method,
                    confidence=conf,
                    data_provenance=provenance,
                    validity_status=t.validity_status.value,
                )
            )
        return classified


class VolumeDeltaEngine:
    """Computes AggressorFlow and VolumeDelta from classified ticks or candle estimates."""

    def from_classified_ticks(
        self,
        symbol: str,
        ticks: list[ClassifiedTick],
        timeframe: str = "TICK",
        previous_delta: float = 0.0,
        previous_change: float = 0.0,
    ) -> tuple[AggressorFlow, VolumeDelta]:
        now = datetime.now(UTC)
        if not ticks:
            return (
                AggressorFlow(
                    flow_id=f"FLOW-{uuid4().hex[:8]}",
                    symbol=symbol,
                    timeframe=timeframe,
                    event_timestamp_utc=now,
                    calculation_timestamp_utc=now,
                    pressure_state=PressureState.UNAVAILABLE,
                    data_provenance=DataProvenance.UNAVAILABLE,
                    validity_status="UNAVAILABLE",
                ),
                VolumeDelta(
                    delta_id=f"DEL-{uuid4().hex[:8]}",
                    symbol=symbol,
                    timeframe=timeframe,
                    event_timestamp_utc=now,
                    calculation_timestamp_utc=now,
                    data_provenance=DataProvenance.UNAVAILABLE,
                    validity_status="UNAVAILABLE",
                ),
            )

        buy_v = sum(
            max(t.trade_volume, 1.0) for t in ticks if t.classification == AggressorSide.BUY
        )
        sell_v = sum(
            max(t.trade_volume, 1.0) for t in ticks if t.classification == AggressorSide.SELL
        )
        unk_v = sum(
            max(t.trade_volume, 1.0) for t in ticks if t.classification == AggressorSide.UNKNOWN
        )
        tot_class = buy_v + sell_v
        net_delta = round(buy_v - sell_v, 4)
        delta_pct = round((net_delta / tot_class) * 100.0, 2) if tot_class > 0 else 0.0
        ratio = round(buy_v / sell_v, 4) if sell_v > 0 else (None if buy_v == 0 else 999.0)

        if delta_pct > 10.0:
            pressure = PressureState.BULLISH_PRESSURE
        elif delta_pct < -10.0:
            pressure = PressureState.BEARISH_PRESSURE
        else:
            pressure = PressureState.BALANCED

        prov = (
            DataProvenance.EXCHANGE_TRADE_FLOW
            if all(t.data_provenance == DataProvenance.EXCHANGE_TRADE_FLOW for t in ticks)
            else DataProvenance.ESTIMATED_TICK_FLOW
        )
        ev_ts = ticks[-1].event_timestamp_utc
        d_change = round(net_delta - previous_delta, 4)
        d_accel = round(d_change - previous_change, 4)

        return (
            AggressorFlow(
                flow_id=f"FLOW-{uuid4().hex[:8]}",
                symbol=symbol,
                timeframe=timeframe,
                event_timestamp_utc=ev_ts,
                calculation_timestamp_utc=now,
                aggressive_buy_volume=round(buy_v, 4),
                aggressive_sell_volume=round(sell_v, 4),
                unclassified_volume=round(unk_v, 4),
                total_classified_volume=round(tot_class, 4),
                buy_sell_ratio=ratio,
                pressure_state=pressure,
                data_provenance=prov,
            ),
            VolumeDelta(
                delta_id=f"DEL-{uuid4().hex[:8]}",
                symbol=symbol,
                timeframe=timeframe,
                event_timestamp_utc=ev_ts,
                calculation_timestamp_utc=now,
                buy_volume=round(buy_v, 4),
                sell_volume=round(sell_v, 4),
                net_delta=net_delta,
                delta_pct=delta_pct,
                delta_change=d_change,
                delta_acceleration=d_accel,
                data_provenance=prov,
            ),
        )

    def estimate_from_candles(
        self, symbol: str, candles: list[NormalizedCandle]
    ) -> list[dict[str, object]]:
        """Explicitly tagged ESTIMATED_TICK_FLOW bar-level delta from candle close position."""
        out: list[dict[str, object]] = []
        for c in candles:
            rng = max(c.high - c.low, 1e-12)
            buy_frac = (c.close - c.low) / rng
            vol = float(c.tick_volume)
            buy_v = round(vol * buy_frac, 4)
            sell_v = round(vol * (1.0 - buy_frac), 4)
            out.append(
                {
                    "timestamp_utc": c.timestamp_utc.isoformat(),
                    "buy_volume": buy_v,
                    "sell_volume": sell_v,
                    "net_delta": round(buy_v - sell_v, 4),
                    "close": c.close,
                    "provenance": DataProvenance.ESTIMATED_TICK_FLOW.value,
                }
            )
        return out


class CVDEngine:
    """Cumulative Volume Delta with Session/Daily/Rolling modes & Price/CVD checks."""

    def compute(
        self,
        symbol: str,
        candles: list[NormalizedCandle],
        mode: str = "ROLLING",
        anchor_index: int = 0,
    ) -> CumulativeVolumeDelta:
        now = datetime.now(UTC)
        if not candles:
            return CumulativeVolumeDelta(
                cvd_id=f"CVD-{uuid4().hex[:8]}",
                symbol=symbol,
                timeframe="UNKNOWN",
                mode=mode,
                event_timestamp_utc=now,
                calculation_timestamp_utc=now,
                data_provenance=DataProvenance.UNAVAILABLE,
                validity_status="UNAVAILABLE",
            )

        tf = candles[-1].timeframe
        deltas = VolumeDeltaEngine().estimate_from_candles(symbol, candles)
        cvd_val = 0.0
        cvd_series: list[dict[str, object]] = []
        prev_day = candles[0].timestamp_utc.date()
        start_idx = max(0, min(anchor_index, len(candles) - 1)) if mode == "ANCHORED" else 0

        for idx in range(start_idx, len(candles)):
            c = candles[idx]
            if mode == "DAILY" and c.timestamp_utc.date() != prev_day:
                cvd_val = 0.0
                prev_day = c.timestamp_utc.date()
            cvd_val = round(cvd_val + float(deltas[idx]["net_delta"]), 4)  # type: ignore[arg-type]
            cvd_series.append(
                {
                    "timestamp_utc": c.timestamp_utc.isoformat(),
                    "delta": deltas[idx]["net_delta"],
                    "cvd": cvd_val,
                    "close": c.close,
                }
            )

        cvd_vals = np.array([float(x["cvd"]) for x in cvd_series], dtype=np.float64)  # type: ignore[arg-type]
        slope = float(cvd_vals[-1] - cvd_vals[0]) / max(len(cvd_vals), 1)
        price_diff = candles[-1].close - candles[start_idx].close
        cvd_diff = cvd_vals[-1] - cvd_vals[0]

        if price_diff > 0 and cvd_diff > 0:
            rel = "PRICE_RISING_CVD_RISING"
        elif price_diff < 0 and cvd_diff < 0:
            rel = "PRICE_FALLING_CVD_FALLING"
        elif price_diff > 0 and cvd_diff < 0:
            rel = "PRICE_RISING_CVD_FALLING"
        elif price_diff < 0 and cvd_diff > 0:
            rel = "PRICE_FALLING_CVD_RISING"
        else:
            rel = "NEUTRAL"

        return CumulativeVolumeDelta(
            cvd_id=f"CVD-{uuid4().hex[:8]}",
            symbol=symbol,
            timeframe=tf,
            mode=mode,
            event_timestamp_utc=candles[-1].timestamp_utc,
            calculation_timestamp_utc=now,
            current_cvd=float(cvd_vals[-1]),
            cvd_high=float(np.max(cvd_vals)),
            cvd_low=float(np.min(cvd_vals)),
            cvd_slope=round(slope, 4),
            price_cvd_relationship=rel,
            series=cvd_series[-100:],
            data_provenance=DataProvenance.ESTIMATED_TICK_FLOW,
        )
