"""Dynamic Multi-Market Symbol Registry for M02 (consumes M01 SymbolDiscoveryService)."""

from datetime import UTC, datetime

from app.market_data.models import InstrumentCategory, NormalizedSymbol
from app.market_data.symbol_discovery import SymbolDiscoveryService
from app.scanner.models import InstrumentSubCategory

FOREX_MAJORS = {"EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "AUDUSD", "NZDUSD"}
FOREX_MINOR_CCYS = {"EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD"}


def classify_sub_category(sym: NormalizedSymbol) -> InstrumentSubCategory:
    """Classify Forex (MAJOR/MINOR/EXOTIC) and Crypto (BTC/ETH/ALT) sub-categories."""
    internal = sym.internal_symbol.upper()
    if sym.category == InstrumentCategory.FOREX:
        if internal in FOREX_MAJORS:
            return InstrumentSubCategory.MAJOR
        if (
            len(internal) == 6
            and internal[:3] in FOREX_MINOR_CCYS
            and internal[3:] in FOREX_MINOR_CCYS
        ):
            return InstrumentSubCategory.MINOR
        return InstrumentSubCategory.EXOTIC

    if sym.category == InstrumentCategory.CRYPTO:
        if internal.startswith("BTC"):
            return InstrumentSubCategory.BTC
        if internal.startswith("ETH"):
            return InstrumentSubCategory.ETH
        return InstrumentSubCategory.ALT

    return InstrumentSubCategory.OTHER


class ScannerSymbolRegistry:
    """Maintains discovered broker instruments and tracks specification changes."""

    def __init__(self, discovery: SymbolDiscoveryService) -> None:
        self.discovery = discovery
        self._symbols: dict[str, NormalizedSymbol] = {}
        self._sub_categories: dict[str, InstrumentSubCategory] = {}
        self._last_updated_utc: dict[str, datetime] = {}
        self._unavailable_symbols: set[str] = set()
        self._spec_changes: list[dict[str, str]] = []

    def sync(self, include_hidden: bool = True) -> list[NormalizedSymbol]:
        """Refresh registry from M01 symbol discovery without duplicating M01 logic."""
        discovered = self.discovery.discover_all(include_hidden=include_hidden)
        now = datetime.now(UTC)

        incoming_names = {s.broker_symbol for s in discovered}
        if discovered:
            self._unavailable_symbols = set(self._symbols.keys()) - incoming_names

        for sym in discovered:
            prev = self._symbols.get(sym.broker_symbol)
            if prev is not None and (
                prev.digits != sym.digits
                or prev.point != sym.point
                or prev.volume_min != sym.volume_min
                or prev.availability_status != sym.availability_status
            ):
                self._spec_changes.append(
                    {
                        "symbol": sym.broker_symbol,
                        "timestamp_utc": now.isoformat(),
                        "change": (
                            f"spec/availability updated "
                            f"(avail: {prev.availability_status} -> {sym.availability_status})"
                        ),
                    }
                )
            self._symbols[sym.broker_symbol] = sym
            self._sub_categories[sym.broker_symbol] = classify_sub_category(sym)
            self._last_updated_utc[sym.broker_symbol] = now

        return discovered

    def get(self, broker_symbol: str) -> NormalizedSymbol | None:
        return self._symbols.get(broker_symbol)

    def get_sub_category(self, broker_symbol: str) -> InstrumentSubCategory:
        return self._sub_categories.get(broker_symbol, InstrumentSubCategory.OTHER)

    def all_symbols(self) -> list[NormalizedSymbol]:
        return list(self._symbols.values())

    @property
    def unavailable_symbols(self) -> set[str]:
        return set(self._unavailable_symbols)

    @property
    def spec_changes(self) -> list[dict[str, str]]:
        return list(self._spec_changes[-50:])
