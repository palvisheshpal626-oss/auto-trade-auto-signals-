"""Data Quality & Validation Engine for M01 Market Data Engine.

Detects invalid prices, spreads, OHLC invariants, duplicates, out-of-order
timestamps, stale ticks, and unexpected interval gaps. Rejected records are
preserved with explicit rejection reasons rather than silently dropped.
"""

from datetime import UTC, datetime

from app.market_data.models import (
    SUPPORTED_TIMEFRAMES,
    DataValidityStatus,
    NormalizedCandle,
    NormalizedSymbol,
    NormalizedTick,
)


class MarketDataValidator:
    """Reusable validation rules for symbols, ticks, and OHLC candles."""

    def __init__(
        self,
        stale_tick_threshold_sec: float = 10.0,
        max_spread_ratio: float = 0.05,
    ) -> None:
        self.stale_tick_threshold_sec = stale_tick_threshold_sec
        self.max_spread_ratio = max_spread_ratio

    def validate_symbol(self, symbol: NormalizedSymbol) -> NormalizedSymbol:
        """Validate symbol metadata invariants."""
        if (
            not symbol.broker_symbol
            or symbol.digits < 0
            or symbol.point <= 0
            or symbol.volume_min <= 0
        ):
            return symbol.model_copy(
                update={
                    "validity_status": DataValidityStatus.INVALID_METADATA,
                    "availability_status": "INVALID_METADATA",
                }
            )
        return symbol

    def validate_tick(
        self,
        tick: NormalizedTick,
        previous_tick: NormalizedTick | None = None,
        now_utc: datetime | None = None,
    ) -> NormalizedTick:
        """Validate a single tick against price, spread, freshness, and order rules."""
        reasons: list[str] = []
        status = DataValidityStatus.VALID
        ref_now = now_utc or datetime.now(UTC)

        # 1. Missing / zero / negative prices
        if tick.bid is None or tick.ask is None:
            reasons.append("Missing Bid or Ask price.")
            status = DataValidityStatus.INVALID_PRICE
        elif tick.bid <= 0 or tick.ask <= 0:
            reasons.append(f"Non-positive price detected (bid={tick.bid}, ask={tick.ask}).")
            status = DataValidityStatus.INVALID_PRICE
        elif tick.last is not None and tick.last < 0:
            reasons.append(f"Negative last price detected (last={tick.last}).")
            status = DataValidityStatus.INVALID_PRICE

        # 2. Ask < Bid or abnormal spread
        if tick.bid is not None and tick.ask is not None and tick.bid > 0 and tick.ask > 0:
            if tick.ask < tick.bid:
                reasons.append(f"Inverted spread: ask ({tick.ask}) < bid ({tick.bid}).")
                status = DataValidityStatus.INVALID_SPREAD
            elif (tick.ask - tick.bid) / tick.bid > self.max_spread_ratio:
                ratio = (tick.ask - tick.bid) / tick.bid
                reasons.append(f"Abnormal spread ratio: {ratio:.4f} > {self.max_spread_ratio}")
                status = DataValidityStatus.INVALID_SPREAD

        # 3. Missing timestamp & staleness
        if tick.broker_timestamp_utc is None:
            reasons.append("Missing broker timestamp.")
            if status == DataValidityStatus.VALID:
                status = DataValidityStatus.STALE
        else:
            age = (ref_now - tick.broker_timestamp_utc).total_seconds()
            if age > self.stale_tick_threshold_sec:
                reasons.append(f"Stale tick: age {age:.2f}s > {self.stale_tick_threshold_sec}s.")
                if status == DataValidityStatus.VALID:
                    status = DataValidityStatus.STALE

        # 4. Duplicate & out-of-order checks relative to previous tick
        if (
            previous_tick is not None
            and tick.broker_timestamp_utc is not None
            and previous_tick.broker_timestamp_utc is not None
        ):
            cur_msc = tick.broker_time_msc or int(tick.broker_timestamp_utc.timestamp() * 1000)
            prev_msc = previous_tick.broker_time_msc or int(
                previous_tick.broker_timestamp_utc.timestamp() * 1000
            )
            if cur_msc < prev_msc:
                reasons.append(f"Out-of-order tick timestamp ({cur_msc} < {prev_msc}).")
                if status == DataValidityStatus.VALID:
                    status = DataValidityStatus.OUT_OF_ORDER
            elif (
                cur_msc == prev_msc
                and tick.bid == previous_tick.bid
                and tick.ask == previous_tick.ask
                and tick.last == previous_tick.last
            ):
                reasons.append("Duplicate tick with identical timestamp and quotes.")
                if status == DataValidityStatus.VALID:
                    status = DataValidityStatus.DUPLICATE

        return tick.model_copy(
            update={
                "validity_status": status,
                "rejection_reasons": reasons,
            }
        )

    def validate_ticks_batch(
        self,
        ticks: list[NormalizedTick],
        now_utc: datetime | None = None,
    ) -> tuple[list[NormalizedTick], list[NormalizedTick]]:
        """Validate a sequence of ticks, returning (valid_ticks, rejected_ticks)."""
        valid: list[NormalizedTick] = []
        rejected: list[NormalizedTick] = []
        prev: NormalizedTick | None = None

        for t in ticks:
            checked = self.validate_tick(t, previous_tick=prev, now_utc=now_utc)
            if checked.validity_status == DataValidityStatus.VALID:
                valid.append(checked)
                prev = checked
            else:
                rejected.append(checked)
                if prev is None and checked.broker_timestamp_utc is not None:
                    prev = checked

        return valid, rejected

    def validate_candles_batch(
        self,
        candles: list[NormalizedCandle],
    ) -> tuple[list[NormalizedCandle], list[NormalizedCandle], list[dict[str, object]]]:
        """Validate OHLC candles, returning (valid, rejected, detected_gaps)."""
        valid: list[NormalizedCandle] = []
        rejected: list[NormalizedCandle] = []
        gaps: list[dict[str, object]] = []

        seen_timestamps: set[datetime] = set()
        prev_ts: datetime | None = None

        for c in candles:
            reasons: list[str] = []
            status = DataValidityStatus.VALID

            if min(c.open, c.high, c.low, c.close) <= 0:
                reasons.append("Non-positive OHLC price.")
                status = DataValidityStatus.INVALID_OHLC
            elif c.high < max(c.open, c.close, c.low) or c.low > min(c.open, c.close, c.high):
                reasons.append(
                    f"Invalid OHLC bounds (O={c.open}, H={c.high}, L={c.low}, C={c.close})."
                )
                status = DataValidityStatus.INVALID_OHLC
            elif c.tick_volume < 0:
                reasons.append(f"Negative tick_volume ({c.tick_volume}).")
                status = DataValidityStatus.INVALID_OHLC

            if c.timestamp_utc in seen_timestamps:
                reasons.append(f"Duplicate candle timestamp {c.timestamp_utc.isoformat()}.")
                if status == DataValidityStatus.VALID:
                    status = DataValidityStatus.DUPLICATE
            elif prev_ts is not None and c.timestamp_utc < prev_ts:
                reasons.append(
                    f"Out-of-order candle {c.timestamp_utc.isoformat()} < {prev_ts.isoformat()}."
                )
                if status == DataValidityStatus.VALID:
                    status = DataValidityStatus.OUT_OF_ORDER

            # Interval gap detection (does NOT reject valid candles, records gap metadata)
            tf_spec = SUPPORTED_TIMEFRAMES.get(c.timeframe.upper())
            if prev_ts is not None and tf_spec is not None and c.timestamp_utc > prev_ts:
                delta_sec = (c.timestamp_utc - prev_ts).total_seconds()
                if delta_sec > tf_spec.seconds * 1.5:
                    gaps.append(
                        {
                            "symbol": c.broker_symbol,
                            "timeframe": c.timeframe,
                            "from_utc": prev_ts.isoformat(),
                            "to_utc": c.timestamp_utc.isoformat(),
                            "missing_seconds": int(delta_sec - tf_spec.seconds),
                        }
                    )

            checked = c.model_copy(update={"validity_status": status, "rejection_reasons": reasons})
            if status == DataValidityStatus.VALID:
                seen_timestamps.add(c.timestamp_utc)
                prev_ts = c.timestamp_utc
                valid.append(checked)
            else:
                rejected.append(checked)

        return valid, rejected, gaps
