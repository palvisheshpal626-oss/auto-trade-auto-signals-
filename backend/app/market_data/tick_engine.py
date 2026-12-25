"""Live & Historical Tick Data Engine (M01)."""

from datetime import UTC, datetime

from app.market_data.models import DataValidityStatus, NormalizedTick
from app.market_data.mt5_service import MT5Service
from app.market_data.normalizer import MarketDataNormalizer
from app.market_data.validator import MarketDataValidator


class TickDataEngine:
    """Retrieves, normalizes, and validates real-time and historical MT5 ticks."""

    def __init__(
        self,
        mt5_service: MT5Service,
        normalizer: MarketDataNormalizer,
        validator: MarketDataValidator,
    ) -> None:
        self.mt5 = mt5_service
        self.normalizer = normalizer
        self.validator = validator
        self._last_valid_ticks: dict[str, NormalizedTick] = {}

    def get_latest_tick(
        self, broker_symbol: str, auto_select: bool = True
    ) -> NormalizedTick | None:
        """Fetch and validate the latest tick for a broker symbol."""
        raw = self.mt5.symbol_info_tick(broker_symbol)
        if raw is None and auto_select and self.mt5.symbol_select(broker_symbol, True):
            raw = self.mt5.symbol_info_tick(broker_symbol)
        if raw is None:
            return None

        now = datetime.now(UTC)
        normalized = self.normalizer.normalize_tick(
            broker_symbol=broker_symbol,
            raw=raw,
            local_receipt_utc=now,
        )
        prev = self._last_valid_ticks.get(broker_symbol)
        validated = self.validator.validate_tick(normalized, previous_tick=prev, now_utc=now)
        if validated.validity_status == DataValidityStatus.VALID:
            self._last_valid_ticks[broker_symbol] = validated
        return validated

    def get_historical_ticks(
        self,
        broker_symbol: str,
        date_from: datetime,
        date_to: datetime | None = None,
        count: int = 1000,
    ) -> tuple[list[NormalizedTick], list[NormalizedTick]]:
        """Fetch historical ticks via Polars normalization and batch validation.

        Returns (valid_ticks, rejected_ticks).
        """
        if date_to is not None:
            raw_ticks = self.mt5.copy_ticks_range(broker_symbol, date_from, date_to)
        else:
            raw_ticks = self.mt5.copy_ticks_from(broker_symbol, date_from, count)

        if raw_ticks is None or len(raw_ticks) == 0:
            return [], []

        now = datetime.now(UTC)
        ticks, _df = self.normalizer.normalize_ticks_polars(
            broker_symbol=broker_symbol,
            raw_ticks=raw_ticks,
            local_receipt_utc=now,
        )
        # Historical ticks are evaluated relative to their own timestamp for freshness
        # so historical backfills aren't marked stale solely for being in the past.
        valid: list[NormalizedTick] = []
        rejected: list[NormalizedTick] = []
        prev: NormalizedTick | None = None
        for t in ticks:
            ref_now = t.broker_timestamp_utc or now
            checked = self.validator.validate_tick(t, previous_tick=prev, now_utc=ref_now)
            if checked.validity_status == DataValidityStatus.VALID:
                valid.append(checked)
                prev = checked
            else:
                rejected.append(checked)
        return valid, rejected
