"""Unified Authoritative Market Registry (M01 + Data Intelligence)."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from app.market_data.models import DataValidityStatus, InstrumentCategory, NormalizedSymbol


class RegistryCategory(StrEnum):
    """Normalized market categories for the Global Market Selector."""

    FOREX = "FOREX"
    CRYPTO = "CRYPTO"
    CRYPTO_SPOT = "CRYPTO_SPOT"
    CRYPTO_PERPETUAL = "CRYPTO_PERPETUAL"
    EQUITY_CFD = "EQUITY_CFD"
    INDEX_CFD = "INDEX_CFD"
    COMMODITY_CFD = "COMMODITY_CFD"
    OTHER = "OTHER"


class TradingStatus(StrEnum):
    """Explicit data and execution availability status."""

    DEMO_EXECUTABLE = "DEMO_EXECUTABLE"
    LIVE_EXECUTABLE = "LIVE_EXECUTABLE"
    TRADABLE = "TRADABLE"
    DATA_ONLY = "DATA_ONLY"
    PAPER_ONLY = "PAPER_ONLY"
    TESTNET = "TESTNET"
    DISABLED = "DISABLED"
    UNSUPPORTED = "UNSUPPORTED"
    UNAVAILABLE = "UNAVAILABLE"


class MarketRegistryItem(BaseModel):
    """Unified instrument record served to all frontend selectors and backend services."""

    instrument_id: str
    symbol: str
    display_name: str
    market_category: RegistryCategory
    market_type: str
    provider: str = "mt5_broker_terminal"
    original_symbol: str = ""
    broker: str = ""
    exchange: str = ""
    venue: str = ""
    base_currency: str = ""
    quote_currency: str = ""
    trading_status: TradingStatus
    data_available: bool = False
    historical_available: bool = False
    live_available: bool = False
    execution_available: bool = False
    supported_timeframes: list[str] = Field(default_factory=list)
    last_updated_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))
    price_precision: int = 5
    volume_precision: int = 2
    contract_type: str = "CFD"
    spread: int = 0


def _volume_precision(step: float) -> int:
    if step <= 0:
        return 2
    s = f"{step:.8f}".rstrip("0")
    if "." not in s:
        return 0
    return len(s.split(".")[1])


def _classify_mt5_category(sym: NormalizedSymbol) -> tuple[RegistryCategory, str]:
    if sym.category == InstrumentCategory.FOREX:
        return RegistryCategory.FOREX, "Forex CFD"
    if sym.category == InstrumentCategory.CRYPTO:
        return RegistryCategory.CRYPTO, "Crypto CFD"
    if sym.category == InstrumentCategory.METALS:
        return RegistryCategory.COMMODITY_CFD, "Commodity CFD"
    if sym.category == InstrumentCategory.INDICES:
        return RegistryCategory.INDEX_CFD, "Index CFD"

    meta_blob = f"{sym.path} {sym.description}".upper()
    if any(k in meta_blob for k in ("STOCK", "EQUIT", "ETF", "SHARE", "NASDAQ", "NYSE", "AMEX")):
        return RegistryCategory.EQUITY_CFD, "Equity CFD"
    if any(k in meta_blob for k in ("OIL", "BRENT", "WTI", "GAS", "COMMODIT", "XAU", "XAG")):
        return RegistryCategory.COMMODITY_CFD, "Commodity CFD"
    return RegistryCategory.OTHER, "CFD"


def _parse_crypto_pair(symbol: str) -> tuple[str, str]:
    s = symbol.upper()
    if "-" in s:
        parts = s.split("-", 1)
        return parts[0], parts[1]
    for quote in ("USDT", "USDC", "BUSD", "USD", "EUR", "BTC", "ETH"):
        if s.endswith(quote) and len(s) > len(quote):
            base = s[: -len(quote)]
            if base.startswith("X") and len(base) == 4:
                base = base[1:]
            if quote.startswith("Z") and len(quote) == 4:
                quote = quote[1:]
            return base, quote
    return s, ""


class MarketRegistryService:
    """Aggregates M01 MT5 symbols and DataIntelligence exchange connectors without duplicating storage."""

    def __init__(
        self,
        market_data: Any,
        data_intelligence: Any = None,
        mt5: Any = None,
        exchange_execution: Any = None,
    ) -> None:
        self.market_data = market_data
        self.data_intelligence = data_intelligence
        self.mt5 = mt5
        self.exchange_execution = exchange_execution
        self._last_ids: set[str] = set()
        self._last_updated_utc: datetime = datetime.now(UTC)
        self._added_count: int = 0
        self._removed_count: int = 0

    async def build_registry(self, refresh: bool = False) -> tuple[list[MarketRegistryItem], dict[str, Any]]:
        """Build the unified registry from live M01 catalog and external exchange connectors."""
        now = datetime.now(UTC)
        mt5_health = self.mt5.health_check() if self.mt5 is not None else {}
        mt5_connected = mt5_health.get("status") == "connected"
        acct_info = mt5_health.get("account") or {}
        broker_name = str(
            mt5_health.get("server")
            or (acct_info.get("server") if isinstance(acct_info, dict) else None)
            or "MT5 Broker"
        )
        mt5_tfs = ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN1"]

        mt5_symbols: list[NormalizedSymbol] = await self.market_data.discover_symbols(
            include_hidden=True,
            refresh=refresh,
        )

        items: list[MarketRegistryItem] = []
        for sym in mt5_symbols:
            cat, market_type = _classify_mt5_category(sym)
            # Determine real trading & data availability
            if not mt5_connected:
                status = TradingStatus.UNAVAILABLE
                data_avail = False
                exec_avail = False
            elif sym.trade_mode == 0 or sym.availability_status != "AVAILABLE":
                status = TradingStatus.DISABLED
                data_avail = sym.validity_status == DataValidityStatus.VALID
                exec_avail = False
            else:
                status = TradingStatus.DEMO_EXECUTABLE
                data_avail = True
                exec_avail = True

            items.append(
                MarketRegistryItem(
                    instrument_id=f"mt5:{broker_name}:{sym.broker_symbol}",
                    symbol=sym.broker_symbol,
                    display_name=sym.description or sym.broker_symbol,
                    market_category=cat,
                    market_type=market_type,
                    provider="mt5_broker_terminal",
                    original_symbol=sym.broker_symbol,
                    broker=broker_name,
                    exchange="MT5",
                    venue=f"MT5 {broker_name}",
                    base_currency=sym.currency_base,
                    quote_currency=sym.currency_profit,
                    trading_status=status,
                    data_available=data_avail,
                    historical_available=mt5_connected,
                    live_available=mt5_connected and sym.trade_mode != 0,
                    execution_available=exec_avail,
                    supported_timeframes=mt5_tfs,
                    last_updated_utc=now,
                    price_precision=sym.digits,
                    volume_precision=_volume_precision(sym.volume_step),
                    contract_type="CFD",
                    spread=sym.spread,
                )
            )

        # Append full dynamically discovered catalogs from MultiMarketIntelligenceEngine (Zero truncation)
        seen_ids: set[str] = {it.instrument_id for it in items}
        mm = getattr(self.data_intelligence, "multi_market", None) if self.data_intelligence is not None else None
        if mm is not None and getattr(mm, "instruments", None):
            mm_tf_map = {
                "1m": "M1", "5m": "M5", "15m": "M15", "30m": "M30",
                "1h": "H1", "4h": "H4", "1d": "D1", "1w": "W1",
            }
            for grp_key, rows in mm.instruments.items():
                for row in rows or []:
                    prov = str(row.get("provider_id") or "")
                    orig = str(row.get("original_symbol") or "")
                    if not orig:
                        continue
                    mkt = str(row.get("market") or "").upper()
                    if grp_key == "CRYPTO_SPOT" or mkt == "CRYPTO_SPOT":
                        cat = RegistryCategory.CRYPTO_SPOT
                        mtype = "Crypto Spot"
                        exch = "Binance Spot" if "binance" in prov else prov
                        ctype = "SPOT"
                    elif grp_key == "CRYPTO_FUTURES" or mkt == "CRYPTO_FUTURES":
                        cat = RegistryCategory.CRYPTO_PERPETUAL
                        mtype = "Crypto Perpetual"
                        exch = "Binance Futures" if "binance" in prov else prov
                        ctype = "PERPETUAL"
                    elif mkt == "FOREX":
                        cat = RegistryCategory.FOREX
                        mtype = "Forex (External Feed)"
                        exch = "biquote.io"
                        ctype = "FX_FEED"
                    elif mkt == "METALS":
                        cat = RegistryCategory.COMMODITY_CFD
                        mtype = "Metal (External Feed)"
                        exch = "biquote.io"
                        ctype = "CFD_FEED"
                    elif mkt == "INDICES":
                        cat = RegistryCategory.INDEX_CFD
                        mtype = "Index (External Feed)"
                        exch = "biquote.io"
                        ctype = "CFD_FEED"
                    elif mkt == "CRYPTO_CFD":
                        cat = RegistryCategory.CRYPTO
                        mtype = "Crypto CFD (External Feed)"
                        exch = "biquote.io"
                        ctype = "CFD_FEED"
                    else:
                        cat = RegistryCategory.OTHER
                        mtype = f"{mkt or 'External'} Feed"
                        exch = "biquote.io" if "biquote" in prov else prov
                        ctype = "FEED"

                    iid = f"{prov}:{exch}:{orig}"
                    if iid in seen_ids:
                        continue
                    seen_ids.add(iid)
                    raw_tfs = row.get("supported_timeframes") or ["1m", "5m", "15m", "30m", "1h", "4h", "1d"]
                    tfs = [mm_tf_map.get(str(t).lower(), str(t).upper()) for t in raw_tfs]
                    base_ccy = str(row.get("base_asset") or "")
                    quote_ccy = str(row.get("quote_asset") or "")
                    if not base_ccy or not quote_ccy:
                        b2, q2 = _parse_crypto_pair(orig)
                        base_ccy = base_ccy or b2
                        quote_ccy = quote_ccy or q2
                    if self.exchange_execution is not None:
                        cap, is_exec = self.exchange_execution.get_registry_capability_for_provider(prov)
                        tr_status = TradingStatus(cap.value)
                    else:
                        tr_status = TradingStatus.DATA_ONLY
                        is_exec = False
                    items.append(
                        MarketRegistryItem(
                            instrument_id=iid,
                            symbol=orig,
                            display_name=str(row.get("description") or f"{base_ccy}/{quote_ccy or 'USD'} ({exch})"),
                            market_category=cat,
                            market_type=mtype,
                            provider=prov,
                            original_symbol=orig,
                            broker="",
                            exchange=exch,
                            venue=exch,
                            base_currency=base_ccy,
                            quote_currency=quote_ccy,
                            trading_status=tr_status,
                            data_available=True,
                            historical_available=True,
                            live_available=True,
                            execution_available=is_exec,
                            supported_timeframes=tfs,
                            last_updated_utc=now,
                            price_precision=int(row.get("quote_precision") or 4),
                            volume_precision=int(row.get("base_precision") or 4),
                            contract_type=ctype,
                            spread=0,
                        )
                    )

        # Append external exchange instruments from DataIntelligence connectors (Kraken/Coinbase etc.)
        if self.data_intelligence is not None and hasattr(self.data_intelligence, "connectors"):
            for conn_id, conn in self.data_intelligence.connectors.items():
                if conn_id in ("binance_spot_public", "binance_futures_public", "biquote_market_data") and mm is not None and mm.instruments.get("CRYPTO_SPOT"):
                    continue
                src = getattr(conn, "source", None)
                if src is None or src.category != "CRYPTO":
                    continue
                markets = set(getattr(src, "supported_markets", []) or [])
                if "CRYPTO_FUTURES" in markets:
                    cat = RegistryCategory.CRYPTO_PERPETUAL
                    market_type = "Crypto Perpetual"
                    contract_type = "PERPETUAL"
                    exch = "Binance Futures" if "binance" in conn_id else src.name
                elif "CRYPTO_SPOT" in markets:
                    cat = RegistryCategory.CRYPTO_SPOT
                    market_type = "Crypto Spot"
                    contract_type = "SPOT"
                    if "binance" in conn_id:
                        exch = "Binance Spot"
                    elif "kraken" in conn_id:
                        exch = "Kraken Spot"
                    elif "coinbase" in conn_id:
                        exch = "Coinbase Spot"
                    else:
                        exch = src.name
                else:
                    continue

                src_status = str(getattr(src, "status", "ACTIVE"))
                is_down = src_status in ("UNAVAILABLE", "DISABLED", "ERROR")
                for inst in getattr(src, "supported_instruments", []) or []:
                    iid = f"{conn_id}:{exch}:{inst}"
                    if iid in seen_ids:
                        continue
                    seen_ids.add(iid)
                    base_ccy, quote_ccy = _parse_crypto_pair(inst)
                    items.append(
                        MarketRegistryItem(
                            instrument_id=iid,
                            symbol=inst,
                            display_name=f"{base_ccy}/{quote_ccy or 'USD'} ({exch})",
                            market_category=cat,
                            market_type=market_type,
                            provider=conn_id,
                            original_symbol=inst,
                            broker="",
                            exchange=exch,
                            venue=exch,
                            base_currency=base_ccy,
                            quote_currency=quote_ccy,
                            trading_status=TradingStatus.UNAVAILABLE if is_down else TradingStatus.DATA_ONLY,
                            data_available=not is_down,
                            historical_available=not is_down,
                            live_available=not is_down,
                            execution_available=False,
                            supported_timeframes=["M1", "M5", "M15", "M30", "H1", "H4", "D1"],
                            last_updated_utc=now,
                            price_precision=2 if "USD" in (quote_ccy or "USD") else 6,
                            volume_precision=4,
                            contract_type=contract_type,
                            spread=0,
                        )
                    )

        current_ids = {it.instrument_id for it in items}
        if self._last_ids:
            self._added_count = len(current_ids - self._last_ids)
            self._removed_count = len(self._last_ids - current_ids)
        self._last_ids = current_ids
        self._last_updated_utc = now

        # Sort: TRADABLE FOREX/CRYPTO first, then DATA_ONLY CRYPTO_SPOT/PERPETUAL, then rest alphabetically
        priority = {
            RegistryCategory.FOREX: 0,
            RegistryCategory.CRYPTO: 1,
            RegistryCategory.CRYPTO_SPOT: 2,
            RegistryCategory.CRYPTO_PERPETUAL: 3,
            RegistryCategory.COMMODITY_CFD: 4,
            RegistryCategory.INDEX_CFD: 5,
            RegistryCategory.EQUITY_CFD: 6,
            RegistryCategory.OTHER: 7,
        }
        items.sort(key=lambda x: (priority.get(x.market_category, 9), 0 if x.execution_available else 1, x.symbol))

        meta = {
            "freshness_utc": now.isoformat(),
            "mt5_connected": mt5_connected,
            "broker_name": broker_name if mt5_connected else "",
            "stale_warning": None if mt5_connected else "MT5 broker disconnected — broker symbols marked UNAVAILABLE.",
            "added_count": self._added_count,
            "removed_count": self._removed_count,
        }
        return items, meta

    @staticmethod
    def filter_items(
        items: list[MarketRegistryItem],
        search: str | None = None,
        category: str | None = None,
        broker: str | None = None,
        exchange: str | None = None,
        executable_only: bool = False,
    ) -> list[MarketRegistryItem]:
        """Filter registry items by search text, category, broker, exchange, or execution flag."""
        q = search.strip().upper() if search else None
        cat_filter: set[str] | None = None
        if category and category.upper() != "ALL":
            raw_cats = {c.strip().upper() for c in category.split(",") if c.strip()}
            if "ALL_CRYPTO" in raw_cats:
                raw_cats.update({"CRYPTO", "CRYPTO_SPOT", "CRYPTO_PERPETUAL"})
            cat_filter = raw_cats

        broker_q = broker.strip().upper() if broker else None
        exch_q = exchange.strip().upper() if exchange else None

        out: list[MarketRegistryItem] = []
        for it in items:
            if cat_filter is not None and it.market_category.value not in cat_filter:
                continue
            if broker_q and broker_q != "ALL" and it.broker.upper() != broker_q:
                continue
            if exch_q and exch_q != "ALL" and it.exchange.upper() != exch_q:
                continue
            if executable_only and not it.execution_available:
                continue
            if q:
                haystack = (
                    f"{it.symbol} {it.original_symbol} {it.display_name} {it.base_currency} "
                    f"{it.quote_currency} {it.broker} {it.exchange} {it.provider} {it.instrument_id}"
                ).upper()
                if q not in haystack:
                    continue
            out.append(it)
        return out
