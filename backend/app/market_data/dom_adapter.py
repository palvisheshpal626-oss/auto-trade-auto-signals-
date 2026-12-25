"""Broker-Specific Depth of Market (DOM) Adapter (M01)."""

from datetime import UTC, datetime
from typing import Any

from loguru import logger

from app.market_data.models import DOMAvailability, DOMLevel, NormalizedDOM
from app.market_data.mt5_service import MT5Service
from app.market_data.normalizer import normalize_internal_symbol

# MT5 BookInfo type constants: 1 = SELL (Ask), 2 = BUY (Bid)
BOOK_TYPE_SELL = 1
BOOK_TYPE_BUY = 2

DOM_LIMITATION_NOTE = (
    "MT5 broker DOM reflects only the liquidity exposed by the connected broker, "
    "not global decentralized Forex order book depth."
)


class DOMAdapter:
    """Manages safe Market Depth subscriptions and snapshots."""

    def __init__(self, mt5_service: MT5Service) -> None:
        self.mt5 = mt5_service
        self._subscribed_symbols: set[str] = set()

    def subscribe(self, broker_symbol: str) -> bool:
        """Subscribe to Market Depth for a symbol if supported."""
        if broker_symbol in self._subscribed_symbols:
            return True
        ok = self.mt5.market_book_add(broker_symbol)
        if ok:
            self._subscribed_symbols.add(broker_symbol)
        return ok

    def unsubscribe(self, broker_symbol: str) -> bool:
        """Unsubscribe from Market Depth for a symbol."""
        ok = self.mt5.market_book_release(broker_symbol)
        self._subscribed_symbols.discard(broker_symbol)
        return ok

    def release_all(self) -> None:
        """Release all active DOM subscriptions cleanly during shutdown."""
        for sym in list(self._subscribed_symbols):
            try:
                self.mt5.market_book_release(sym)
            except Exception as exc:
                logger.warning("Failed to release DOM for {}: {}", sym, exc)
            finally:
                self._subscribed_symbols.discard(sym)

    def get_snapshot(self, broker_symbol: str) -> NormalizedDOM:
        """Retrieve a normalized DOM snapshot or explicitly report unavailability."""
        now = datetime.now(UTC)
        internal = normalize_internal_symbol(broker_symbol)

        if not self.subscribe(broker_symbol):
            return NormalizedDOM(
                broker_symbol=broker_symbol,
                internal_symbol=internal,
                availability=DOMAvailability.UNAVAILABLE,
                local_receipt_utc=now,
                limitation_note=(
                    f"Broker DOM unavailable or subscription failed for {broker_symbol}. "
                    + DOM_LIMITATION_NOTE
                ),
            )

        entries: list[Any] = self.mt5.market_book_get(broker_symbol)
        if not entries:
            return NormalizedDOM(
                broker_symbol=broker_symbol,
                internal_symbol=internal,
                availability=DOMAvailability.UNAVAILABLE,
                local_receipt_utc=now,
                limitation_note=(
                    f"Broker returned empty Market Depth for {broker_symbol}. "
                    + DOM_LIMITATION_NOTE
                ),
            )

        bids: list[DOMLevel] = []
        asks: list[DOMLevel] = []
        for entry in entries:
            is_dict = isinstance(entry, dict)
            book_type = int((entry.get("type", 0) if is_dict else getattr(entry, "type", 0)) or 0)
            price = float(
                (entry.get("price", 0.0) if is_dict else getattr(entry, "price", 0.0)) or 0.0
            )
            volume = float(
                (entry.get("volume", 0.0) if is_dict else getattr(entry, "volume", 0.0)) or 0.0
            )
            vol_real_raw = (
                entry.get("volume_real", None) if is_dict else getattr(entry, "volume_real", None)
            )
            vol_real = float(vol_real_raw) if vol_real_raw not in (None, 0.0) else None
            if price <= 0:
                continue
            level = DOMLevel(price=price, volume=volume, volume_real=vol_real)
            if book_type == BOOK_TYPE_BUY:
                bids.append(level)
            elif book_type == BOOK_TYPE_SELL:
                asks.append(level)

        bids.sort(key=lambda x: x.price, reverse=True)
        asks.sort(key=lambda x: x.price)

        return NormalizedDOM(
            broker_symbol=broker_symbol,
            internal_symbol=internal,
            availability=DOMAvailability.BROKER_DOM,
            bids=bids,
            asks=asks,
            local_receipt_utc=now,
            limitation_note=DOM_LIMITATION_NOTE,
        )
