"""Historical OHLC Data Engine for all 21 MT5 Timeframes (M01)."""

from datetime import UTC, datetime, timedelta
from typing import Any

from app.market_data.models import SUPPORTED_TIMEFRAMES
from app.market_data.mt5_service import MT5Service
from app.market_data.normalizer import MarketDataNormalizer
from app.market_data.validator import MarketDataValidator


class OHLCEngine:
    """Retrieves, normalizes, and validates historical OHLC candles across all MT5 timeframes."""

    def __init__(
        self,
        mt5_service: MT5Service,
        normalizer: MarketDataNormalizer,
        validator: MarketDataValidator,
        max_chunk_bars: int = 5000,
    ) -> None:
        self.mt5 = mt5_service
        self.normalizer = normalizer
        self.validator = validator
        self.max_chunk_bars = max_chunk_bars

    def get_candles_by_count(
        self,
        broker_symbol: str,
        timeframe: str,
        count: int = 500,
        start_pos: int = 0,
    ) -> dict[str, Any]:
        """Retrieve recent OHLC bars by count (chunked if count > max_chunk_bars)."""
        tf_key = timeframe.upper()
        tf_spec = SUPPORTED_TIMEFRAMES.get(tf_key)
        if tf_spec is None:
            raise ValueError(f"Unsupported timeframe: {timeframe}")

        tf_const = self.mt5.get_timeframe_constant(tf_spec.mt5_constant_name)
        if tf_const is None:
            return {
                "symbol": broker_symbol,
                "timeframe": tf_key,
                "valid_candles": [],
                "rejected_candles": [],
                "gaps": [],
                "error": f"MT5 constant {tf_spec.mt5_constant_name} unavailable.",
            }

        all_raw: list[Any] = []
        remaining = max(0, count)
        offset = max(0, start_pos)

        while remaining > 0:
            batch_size = min(remaining, self.max_chunk_bars)
            raw = self.mt5.copy_rates_from_pos(broker_symbol, tf_const, offset, batch_size)
            if (raw is None or len(raw) == 0) and offset == 0:
                if self.mt5.symbol_select(broker_symbol, True):
                    raw = self.mt5.copy_rates_from_pos(broker_symbol, tf_const, offset, batch_size)
            if raw is None or len(raw) == 0:
                break
            all_raw.extend(list(raw))
            if len(raw) < batch_size:
                break
            remaining -= len(raw)
            offset += len(raw)

        return self._process_raw_rates(broker_symbol, tf_key, all_raw)

    def get_candles_by_range(
        self,
        broker_symbol: str,
        timeframe: str,
        date_from: datetime,
        date_to: datetime,
    ) -> dict[str, Any]:
        """Retrieve OHLC bars within [date_from, date_to] using chunked time windows."""
        tf_key = timeframe.upper()
        tf_spec = SUPPORTED_TIMEFRAMES.get(tf_key)
        if tf_spec is None:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        if date_from >= date_to:
            raise ValueError("date_from must be strictly earlier than date_to.")

        tf_const = self.mt5.get_timeframe_constant(tf_spec.mt5_constant_name)
        if tf_const is None:
            return {
                "symbol": broker_symbol,
                "timeframe": tf_key,
                "valid_candles": [],
                "rejected_candles": [],
                "gaps": [],
                "error": f"MT5 constant {tf_spec.mt5_constant_name} unavailable.",
            }

        # Chunk large date ranges so no single IPC call exceeds ~max_chunk_bars
        chunk_span = timedelta(seconds=tf_spec.seconds * self.max_chunk_bars)
        cursor = date_from.astimezone(UTC) if date_from.tzinfo else date_from.replace(tzinfo=UTC)
        end_utc = date_to.astimezone(UTC) if date_to.tzinfo else date_to.replace(tzinfo=UTC)

        all_raw: list[Any] = []
        while cursor < end_utc:
            chunk_end = min(cursor + chunk_span, end_utc)
            raw = self.mt5.copy_rates_range(broker_symbol, tf_const, cursor, chunk_end)
            if raw is not None and len(raw) > 0:
                all_raw.extend(list(raw))
            cursor = chunk_end

        return self._process_raw_rates(broker_symbol, tf_key, all_raw)

    def _process_raw_rates(
        self, broker_symbol: str, tf_key: str, raw_rates: list[Any]
    ) -> dict[str, Any]:
        if not raw_rates:
            return {
                "symbol": broker_symbol,
                "timeframe": tf_key,
                "valid_candles": [],
                "rejected_candles": [],
                "gaps": [],
            }

        candles, _df = self.normalizer.normalize_rates_polars(
            broker_symbol=broker_symbol,
            timeframe=tf_key,
            raw_rates=raw_rates,
        )
        valid, rejected, gaps = self.validator.validate_candles_batch(candles)
        return {
            "symbol": broker_symbol,
            "timeframe": tf_key,
            "valid_candles": valid,
            "rejected_candles": rejected,
            "gaps": gaps,
        }
