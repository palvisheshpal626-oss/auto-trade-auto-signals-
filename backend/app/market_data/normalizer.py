"""Polars-powered Multi-Source Data Normalization Layer for M01.

Normalizes MT5 symbol metadata, ticks, and OHLC bars into typed Pydantic models
and Polars DataFrames while preserving original broker symbols and raw values.
"""

import re
from datetime import UTC, datetime
from typing import Any

import polars as pl

from app.market_data.models import (
    InstrumentCategory,
    NormalizedCandle,
    NormalizedSymbol,
    NormalizedTick,
)

# Common Forex ISO currency codes for metadata-driven classification
FOREX_CURRENCIES = {
    "USD",
    "EUR",
    "GBP",
    "JPY",
    "CHF",
    "CAD",
    "AUD",
    "NZD",
    "CNH",
    "CNY",
    "HKD",
    "SGD",
    "SEK",
    "NOK",
    "DKK",
    "ZAR",
    "MXN",
    "TRY",
    "PLN",
    "INR",
}
CRYPTO_TOKENS = {
    "BTC",
    "ETH",
    "SOL",
    "XRP",
    "ADA",
    "BNB",
    "DOGE",
    "LTC",
    "AVAX",
    "DOT",
    "MATIC",
    "LINK",
    "UNI",
    "TON",
    "BCH",
    "SHIB",
}
METAL_CODES = {"XAU", "XAG", "XPT", "XPD", "GOLD", "SILVER"}
INDEX_HINTS = ("US30", "US500", "SPX", "NAS100", "NDX", "GER40", "DAX", "UK100", "JP225", "HK50")

SUFFIX_PATTERN = re.compile(r"([._-][A-Za-z0-9]+|[a-z])$")


def _field(obj: Any, name: str, default: Any = 0) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    try:
        return obj[name]
    except (KeyError, IndexError, TypeError, ValueError):
        return getattr(obj, name, default)


def normalize_internal_symbol(broker_symbol: str) -> str:
    """Create a canonical internal identifier while preserving original broker_symbol."""
    cleaned = broker_symbol.strip()
    # Strip common broker suffixes like .a, .pro, _i, -ECN, or trailing lowercase 'm'
    stripped = SUFFIX_PATTERN.sub("", cleaned)
    return (stripped or cleaned).upper()


def classify_symbol(
    broker_symbol: str,
    path: str = "",
    description: str = "",
    currency_base: str = "",
    currency_profit: str = "",
) -> InstrumentCategory:
    """Classify a broker symbol using metadata and configurable heuristics."""
    internal = normalize_internal_symbol(broker_symbol)
    meta_blob = f"{path} {description} {currency_base} {currency_profit}".upper()

    if any(k in meta_blob for k in ("STOCK", "EQUIT", "ETF", "SHARE", "NASDAQ", "NYSE", "AMEX")):
        return InstrumentCategory.OTHER

    if any(m in internal for m in METAL_CODES) or "GOLD" in meta_blob or "SILVER" in meta_blob:
        return InstrumentCategory.METALS

    if (
        "CRYPTO" in meta_blob
        or currency_base.upper() in CRYPTO_TOKENS
        or (
            any(internal.startswith(tok) for tok in CRYPTO_TOKENS)
            and currency_base.upper() != currency_profit.upper()
        )
    ):
        return InstrumentCategory.CRYPTO

    if "INDICES" in meta_blob or "INDEX" in meta_blob or any(h in internal for h in INDEX_HINTS):
        return InstrumentCategory.INDICES

    if (
        "FOREX" in meta_blob
        or "FX" in meta_blob
        or (
            currency_base.upper() in FOREX_CURRENCIES
            and currency_profit.upper() in FOREX_CURRENCIES
            and currency_base.upper() != currency_profit.upper()
        )
        or (
            len(internal) == 6
            and internal[:3] in FOREX_CURRENCIES
            and internal[3:] in FOREX_CURRENCIES
            and internal[:3] != internal[3:]
        )
    ):
        return InstrumentCategory.FOREX

    return InstrumentCategory.OTHER


def _safe_utc_from_epoch(ts_sec: float | int | None, ts_msc: int | None = None) -> datetime | None:
    if ts_msc is not None and ts_msc > 0:
        return datetime.fromtimestamp(ts_msc / 1000.0, tz=UTC)
    if ts_sec is not None and ts_sec > 0:
        return datetime.fromtimestamp(float(ts_sec), tz=UTC)
    return None


class MarketDataNormalizer:
    """Centralized Polars normalization engine for MT5 symbols, ticks, and OHLC."""

    def normalize_symbol(self, raw: Any) -> NormalizedSymbol:
        """Convert an MT5 SymbolInfo object or dict into a NormalizedSymbol."""
        get = raw.get if isinstance(raw, dict) else lambda k, d=None: getattr(raw, k, d)

        broker_symbol = str(get("name", "") or "")
        path = str(get("path", "") or "")
        description = str(get("description", "") or "")
        currency_base = str(get("currency_base", "") or "")
        currency_profit = str(get("currency_profit", "") or "")
        currency_margin = str(get("currency_margin", "") or "")

        category = classify_symbol(
            broker_symbol=broker_symbol,
            path=path,
            description=description,
            currency_base=currency_base,
            currency_profit=currency_profit,
        )

        bid = get("bid", None)
        ask = get("ask", None)
        last = get("last", None)
        trade_mode = int(get("trade_mode", 0) or 0)
        availability = "AVAILABLE" if trade_mode != 0 else "DISABLED_OR_VIEW_ONLY"

        raw_cs = get("trade_contract_size", get("contract_size", None))
        if raw_cs not in (None, 0, 0.0):
            contract_size = float(raw_cs)
        elif category == InstrumentCategory.FOREX:
            contract_size = 100000.0
        elif category == InstrumentCategory.CRYPTO:
            contract_size = 1.0
        else:
            contract_size = 0.0

        return NormalizedSymbol(
            broker_symbol=broker_symbol,
            internal_symbol=normalize_internal_symbol(broker_symbol),
            category=category,
            description=description,
            path=path,
            currency_base=currency_base,
            currency_profit=currency_profit,
            currency_margin=currency_margin,
            digits=int(get("digits", 5) or 5),
            point=float(get("point", 0.00001) or 0.00001),
            tick_size=float(get("trade_tick_size", get("tick_size", 0.00001)) or 0.00001),
            tick_value=float(get("trade_tick_value", get("tick_value", 0.0)) or 0.0),
            contract_size=contract_size,
            volume_min=float(get("volume_min", 0.01) or 0.01),
            volume_max=float(get("volume_max", 100.0) or 100.0),
            volume_step=float(get("volume_step", 0.01) or 0.01),
            trade_mode=trade_mode,
            execution_mode=int(get("trade_exemode", get("execution_mode", 0)) or 0),
            filling_mode=int(get("filling_mode", 0) or 0),
            calc_mode=int(get("trade_calc_mode", get("calc_mode", 0)) or 0),
            spread=int(get("spread", 0) or 0),
            spread_float=bool(get("spread_float", True)),
            visible=bool(get("visible", False)),
            select=bool(get("select", False)),
            bid=float(bid) if bid not in (None, 0.0) else None,
            ask=float(ask) if ask not in (None, 0.0) else None,
            last=float(last) if last not in (None, 0.0) else None,
            availability_status=availability,
            data_source="MT5",
        )

    def normalize_symbols_batch(self, raw_symbols: list[Any]) -> list[NormalizedSymbol]:
        """Batch-normalize MT5 symbols."""
        return [self.normalize_symbol(s) for s in raw_symbols]

    def normalize_tick(
        self,
        broker_symbol: str,
        raw: Any,
        local_receipt_utc: datetime | None = None,
    ) -> NormalizedTick:
        """Convert an MT5 Tick object or dict into a NormalizedTick."""
        get = raw.get if isinstance(raw, dict) else lambda k, d=None: getattr(raw, k, d)
        receipt = local_receipt_utc or datetime.now(UTC)

        bid_raw = get("bid", None)
        ask_raw = get("ask", None)
        last_raw = get("last", None)

        bid = float(bid_raw) if bid_raw is not None else None
        ask = float(ask_raw) if ask_raw is not None else None
        last = float(last_raw) if last_raw not in (None, 0.0) else None

        spread: float | None = None
        mid_price: float | None = None
        if bid is not None and ask is not None and bid > 0 and ask > 0:
            spread = round(ask - bid, 8)
            mid_price = round((bid + ask) / 2.0, 8)

        ts_sec = get("time", None)
        ts_msc = get("time_msc", None)
        broker_ts = _safe_utc_from_epoch(
            ts_sec=float(ts_sec) if ts_sec is not None else None,
            ts_msc=int(ts_msc) if ts_msc is not None else None,
        )
        freshness = (
            round((receipt - broker_ts).total_seconds(), 3) if broker_ts is not None else None
        )

        vol_real_raw = get("volume_real", None)
        return NormalizedTick(
            broker_symbol=broker_symbol,
            internal_symbol=normalize_internal_symbol(broker_symbol),
            bid=bid,
            ask=ask,
            last=last,
            volume=float(get("volume", 0.0) or 0.0),
            volume_real=float(vol_real_raw) if vol_real_raw not in (None, 0.0) else None,
            flags=int(get("flags", 0) or 0),
            broker_timestamp_utc=broker_ts,
            broker_time_msc=int(ts_msc) if ts_msc is not None else None,
            local_receipt_utc=receipt,
            spread=spread,
            mid_price=mid_price,
            freshness_seconds=freshness,
            data_source="MT5",
        )

    def normalize_ticks_polars(
        self,
        broker_symbol: str,
        raw_ticks: Any,
        local_receipt_utc: datetime | None = None,
    ) -> tuple[list[NormalizedTick], pl.DataFrame]:
        """Batch-normalize MT5 ticks using Polars for high-speed tabular processing."""
        receipt = local_receipt_utc or datetime.now(UTC)
        if raw_ticks is None or len(raw_ticks) == 0:
            return [], pl.DataFrame()

        records = [
            {
                "time": int(_field(t, "time", 0)),
                "time_msc": int(_field(t, "time_msc", 0)),
                "bid": float(_field(t, "bid", 0.0)),
                "ask": float(_field(t, "ask", 0.0)),
                "last": float(_field(t, "last", 0.0)),
                "volume": float(_field(t, "volume", 0.0)),
                "volume_real": float(_field(t, "volume_real", 0.0)),
                "flags": int(_field(t, "flags", 0)),
            }
            for t in raw_ticks
        ]

        df = (
            pl.DataFrame(records)
            .with_columns(
                pl.lit(broker_symbol).alias("broker_symbol"),
                pl.lit(normalize_internal_symbol(broker_symbol)).alias("internal_symbol"),
                pl.when((pl.col("bid") > 0) & (pl.col("ask") > 0))
                .then(pl.col("ask") - pl.col("bid"))
                .otherwise(None)
                .alias("spread"),
            )
            .sort("time_msc")
        )

        ticks = [self.normalize_tick(broker_symbol, row, receipt) for row in df.to_dicts()]
        return ticks, df

    def normalize_rates_polars(
        self,
        broker_symbol: str,
        timeframe: str,
        raw_rates: Any,
    ) -> tuple[list[NormalizedCandle], pl.DataFrame]:
        """Batch-normalize MT5 OHLC rates into chronological Polars DataFrame + models."""
        if raw_rates is None or len(raw_rates) == 0:
            return [], pl.DataFrame()

        internal = normalize_internal_symbol(broker_symbol)
        tf_upper = timeframe.upper()

        records = [
            {
                "time": int(_field(r, "time", 0)),
                "open": float(_field(r, "open", 0.0)),
                "high": float(_field(r, "high", 0.0)),
                "low": float(_field(r, "low", 0.0)),
                "close": float(_field(r, "close", 0.0)),
                "tick_volume": int(_field(r, "tick_volume", 0)),
                "spread": int(_field(r, "spread", 0)),
                "real_volume": int(_field(r, "real_volume", 0)),
            }
            for r in raw_rates
        ]

        df = (
            pl.DataFrame(records)
            .with_columns(
                pl.lit(broker_symbol).alias("broker_symbol"),
                pl.lit(internal).alias("internal_symbol"),
                pl.lit(tf_upper).alias("timeframe"),
                pl.from_epoch(pl.col("time"), time_unit="s")
                .dt.replace_time_zone("UTC")
                .alias("timestamp_utc"),
            )
            .sort("time")
        )

        candles: list[NormalizedCandle] = []
        for row in df.to_dicts():
            real_vol = row["real_volume"]
            candles.append(
                NormalizedCandle(
                    broker_symbol=broker_symbol,
                    internal_symbol=internal,
                    timeframe=tf_upper,
                    timestamp_utc=row["timestamp_utc"],
                    open=row["open"],
                    high=row["high"],
                    low=row["low"],
                    close=row["close"],
                    tick_volume=row["tick_volume"],
                    # Preserve unavailability: 0 in MT5 Forex means unavailable real volume
                    real_volume=real_vol if real_vol and real_vol > 0 else None,
                    spread=row["spread"] if row["spread"] is not None else None,
                    data_source="MT5",
                )
            )
        return candles, df
