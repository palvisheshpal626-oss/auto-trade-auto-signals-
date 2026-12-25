"""Broker Symbol Discovery Service (M01)."""

from app.market_data.models import InstrumentCategory, NormalizedSymbol
from app.market_data.mt5_service import MT5Service
from app.market_data.normalizer import MarketDataNormalizer
from app.market_data.validator import MarketDataValidator


class SymbolDiscoveryService:
    """Discovers and normalizes broker-supported instruments from MT5."""

    def __init__(
        self,
        mt5_service: MT5Service,
        normalizer: MarketDataNormalizer,
        validator: MarketDataValidator,
    ) -> None:
        self.mt5 = mt5_service
        self.normalizer = normalizer
        self.validator = validator
        self._catalog: dict[str, NormalizedSymbol] = {}

    def discover_all(
        self,
        include_hidden: bool = True,
        group: str | None = None,
    ) -> list[NormalizedSymbol]:
        """Query MT5 for all symbols (visible + hidden when exposed) and normalize."""
        raw_symbols = self.mt5.symbols_get(group=group)
        if not raw_symbols:
            return []

        results: list[NormalizedSymbol] = []
        new_catalog: dict[str, NormalizedSymbol] = {}

        for raw in raw_symbols:
            sym = self.normalizer.normalize_symbol(raw)
            if not include_hidden and not sym.visible:
                continue
            validated = self.validator.validate_symbol(sym)
            results.append(validated)
            new_catalog[validated.broker_symbol] = validated

        if group is None:
            self._catalog = new_catalog
        else:
            self._catalog.update(new_catalog)
        return results

    def get_symbol(self, broker_symbol: str) -> NormalizedSymbol | None:
        """Retrieve a single symbol specification (live from MT5 or cached)."""
        raw = self.mt5.symbol_info(broker_symbol)
        if raw is not None:
            sym = self.validator.validate_symbol(self.normalizer.normalize_symbol(raw))
            self._catalog[sym.broker_symbol] = sym
            return sym
        return self._catalog.get(broker_symbol)

    def filter_symbols(
        self,
        symbols: list[NormalizedSymbol] | None = None,
        category: InstrumentCategory | None = None,
        visible_only: bool = False,
        search: str | None = None,
    ) -> list[NormalizedSymbol]:
        """Filter discovered symbols by category, visibility, or search query."""
        source = symbols if symbols is not None else list(self._catalog.values())
        q = search.strip().upper() if search else None

        filtered: list[NormalizedSymbol] = []
        for s in source:
            if category is not None and s.category != category:
                continue
            if visible_only and not s.visible:
                continue
            if q and (
                q not in s.broker_symbol.upper()
                and q not in s.internal_symbol.upper()
                and q not in s.description.upper()
            ):
                continue
            filtered.append(s)
        return filtered

    @property
    def cached_count(self) -> int:
        return len(self._catalog)
