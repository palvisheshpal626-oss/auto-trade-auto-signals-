"""Tests for the Centralized Authoritative Market Registry (M01 + Data Intelligence)."""

from types import SimpleNamespace

import pytest

from app.market_data.models import DataValidityStatus, InstrumentCategory, NormalizedSymbol
from app.market_data.registry import MarketRegistryService, RegistryCategory, TradingStatus


class _MockMT5:
    def __init__(self, connected: bool = True) -> None:
        self.connected = connected

    def health_check(self) -> dict[str, object]:
        return {
            "status": "connected" if self.connected else "disconnected",
            "server": "MetaQuotes-Demo" if self.connected else "",
        }


class _MockMarketData:
    def __init__(self, symbols: list[NormalizedSymbol]) -> None:
        self._symbols = symbols

    async def discover_symbols(
        self,
        include_hidden: bool = True,
        refresh: bool = False,
    ) -> list[NormalizedSymbol]:
        return list(self._symbols)


class _MockConnector:
    def __init__(self, id_: str, name: str, category: str, markets: list[str], instruments: list[str], status: str = "ACTIVE") -> None:
        self.source = SimpleNamespace(
            id=id_,
            name=name,
            category=category,
            supported_markets=markets,
            supported_instruments=instruments,
            status=status,
        )


class _MockDataIntelligence:
    def __init__(self) -> None:
        self.connectors = {
            "binance_spot_public": _MockConnector(
                "binance_spot_public",
                "Binance Spot Public Market Data",
                "CRYPTO",
                ["CRYPTO_SPOT"],
                ["BTCUSDT", "ETHUSDT"],
            ),
            "binance_futures_public": _MockConnector(
                "binance_futures_public",
                "Binance USD-M Futures Public Data",
                "CRYPTO",
                ["CRYPTO_FUTURES"],
                ["BTCUSDT", "SOLUSDT"],
            ),
        }


def _make_sym(
    broker_symbol: str,
    category: InstrumentCategory,
    base: str = "EUR",
    quote: str = "USD",
    path: str = "Forex\\Majors",
    desc: str = "",
    trade_mode: int = 4,
    avail: str = "AVAILABLE",
) -> NormalizedSymbol:
    return NormalizedSymbol(
        broker_symbol=broker_symbol,
        internal_symbol=broker_symbol,
        category=category,
        description=desc or broker_symbol,
        path=path,
        currency_base=base,
        currency_profit=quote,
        currency_margin=base,
        trade_mode=trade_mode,
        availability_status=avail,
        validity_status=DataValidityStatus.VALID,
    )


@pytest.mark.asyncio
async def test_registry_separates_venues_and_categories() -> None:
    mt5_syms = [
        _make_sym("EURUSD", InstrumentCategory.FOREX, "EUR", "USD", desc="Euro vs US Dollar"),
        _make_sym("GBPUSD", InstrumentCategory.FOREX, "GBP", "USD", desc="Pound vs US Dollar"),
        _make_sym("BTCUSD", InstrumentCategory.CRYPTO, "BTC", "USD", path="Crypto\\CFD", desc="Bitcoin CFD"),
        _make_sym("XAUUSD", InstrumentCategory.METALS, "XAU", "USD", path="Metals", desc="Gold vs US Dollar"),
        _make_sym("US500", InstrumentCategory.INDICES, "USD", "USD", path="Indices", desc="S&P 500 Index"),
        _make_sym("BTCL", InstrumentCategory.OTHER, "USD", "USD", path="Stocks\\NASDAQ\\ETF", desc="2x Bitcoin ETF"),
        _make_sym("EURCHF", InstrumentCategory.FOREX, "EUR", "CHF", trade_mode=0, desc="Disabled pair"),
    ]
    md = _MockMarketData(mt5_syms)
    svc = MarketRegistryService(market_data=md, data_intelligence=_MockDataIntelligence(), mt5=_MockMT5(connected=True))

    items, meta = await svc.build_registry(refresh=True)
    assert meta["mt5_connected"] is True
    assert meta["broker_name"] == "MetaQuotes-Demo"

    by_id = {it.instrument_id: it for it in items}
    assert "mt5:MetaQuotes-Demo:EURUSD" in by_id
    assert "binance_spot_public:Binance Spot:BTCUSDT" in by_id
    assert "binance_futures_public:Binance Futures:BTCUSDT" in by_id
    assert "mt5:MetaQuotes-Demo:BTCUSD" in by_id

    # Duplicate BTCUSDT across Spot and Perpetual remain distinct
    spot_btc = by_id["binance_spot_public:Binance Spot:BTCUSDT"]
    perp_btc = by_id["binance_futures_public:Binance Futures:BTCUSDT"]
    assert spot_btc.market_category == RegistryCategory.CRYPTO_SPOT
    assert perp_btc.market_category == RegistryCategory.CRYPTO_PERPETUAL
    assert spot_btc.execution_available is False
    assert spot_btc.trading_status == TradingStatus.DATA_ONLY
    assert perp_btc.execution_available is False

    # MT5 Equity ETF is EQUITY_CFD, not CRYPTO
    btcl = by_id["mt5:MetaQuotes-Demo:BTCL"]
    assert btcl.market_category == RegistryCategory.EQUITY_CFD

    # Disabled MT5 symbol is DISABLED and not executable
    eurchf = by_id["mt5:MetaQuotes-Demo:EURCHF"]
    assert eurchf.trading_status == TradingStatus.DISABLED
    assert eurchf.execution_available is False

    # Search by base currency, category, exchange
    eur_items = svc.filter_items(items, search="EUR")
    assert any(i.symbol == "EURUSD" for i in eur_items)
    crypto_items = svc.filter_items(items, category="ALL_CRYPTO")
    assert {i.symbol for i in crypto_items} >= {"BTCUSD", "BTCUSDT", "ETHUSDT", "SOLUSDT"}
    exec_only = svc.filter_items(items, executable_only=True)
    assert all(i.execution_available for i in exec_only)
    assert "BTCUSDT" not in {i.symbol for i in exec_only}

    # Dynamic refresh detects newly added instrument
    mt5_syms.append(_make_sym("USDJPY", InstrumentCategory.FOREX, "USD", "JPY", desc="US Dollar vs Yen"))
    items2, meta2 = await svc.build_registry(refresh=True)
    assert meta2["added_count"] == 1
    assert any(i.symbol == "USDJPY" for i in items2)


@pytest.mark.asyncio
async def test_registry_marks_unavailable_when_mt5_disconnected() -> None:
    mt5_syms = [_make_sym("EURUSD", InstrumentCategory.FOREX, "EUR", "USD")]
    svc = MarketRegistryService(market_data=_MockMarketData(mt5_syms), data_intelligence=None, mt5=_MockMT5(connected=False))
    items, meta = await svc.build_registry(refresh=True)
    assert meta["mt5_connected"] is False
    assert meta["stale_warning"] is not None
    assert items[0].trading_status == TradingStatus.UNAVAILABLE
    assert items[0].execution_available is False
