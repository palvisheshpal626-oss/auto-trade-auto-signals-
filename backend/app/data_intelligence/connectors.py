"""Reusable multi-source market data connectors (Forex, Crypto, Macro, News)."""

from __future__ import annotations

import time
from datetime import UTC, datetime

import httpx

from app.data_intelligence.models import (
    DataClassification,
    DataSourceRecord,
    NormalizedMarketRecord,
    SourceStatus,
)

USER_AGENT = "AI-Autonomous-Trading-System/1.0 (Personal Research)"


class ConnectorProbeResult:
    def __init__(
        self,
        status: SourceStatus,
        latency_ms: float,
        error: str | None = None,
        sample_count: int = 0,
    ) -> None:
        self.status = status
        self.latency_ms = latency_ms
        self.error = error
        self.sample_count = sample_count


class BaseDataConnector:
    source: DataSourceRecord

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        raise NotImplementedError

    async def fetch_quote(
        self, client: httpx.AsyncClient, symbol: str
    ) -> NormalizedMarketRecord | None:
        return None

    async def fetch_candles(
        self, client: httpx.AsyncClient, symbol: str, timeframe: str = "1h", limit: int = 50
    ) -> list[NormalizedMarketRecord]:
        return []

    def _capture_rate_headers(self, headers: Any) -> None:
        if headers is None:
            return
        try:
            uw = headers.get("x-mbx-used-weight-1m") or headers.get("X-MBX-USED-WEIGHT-1M")
            if uw is not None:
                self.source.used_weight_1m = int(uw)
            rem = headers.get("x-ratelimit-remaining") or headers.get("X-RateLimit-Remaining")
            if rem is not None:
                self.source.rate_limit_remaining = int(rem)
            lim = headers.get("x-ratelimit-limit") or headers.get("X-RateLimit-Limit")
            if lim is not None:
                self.source.rate_limit_limit = int(lim)
        except Exception:
            pass

    async def discover_symbols(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        return []

    async def fetch_orderbook(
        self, client: httpx.AsyncClient, symbol: str, limit: int = 20
    ) -> NormalizedMarketRecord | None:
        return None


def _map_http_status(code: int) -> SourceStatus:
    if code == 429 or code == 418:
        return SourceStatus.RATE_LIMITED
    if code in (401, 403):
        return SourceStatus.AUTH_REQUIRED
    if 200 <= code < 300:
        return SourceStatus.HEALTHY
    return SourceStatus.DEGRADED


class BinancePublicConnector(BaseDataConnector):
    def __init__(self) -> None:
        self.base_url = "https://data-api.binance.vision/api/v3"
        self.ws_url = "wss://data-stream.binance.vision/ws/!miniTicker@arr"
        self.source = DataSourceRecord(
            id="binance_spot_public",
            name="Binance Spot Public Market Data",
            category="CRYPTO",
            api_url="https://data-api.binance.vision/api/v3",
            docs_url="https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints",
            data_types=[
                "SPOT_TICKER",
                "OHLC_KLINES",
                "ORDER_BOOK_L2",
                "RECENT_TRADES",
                "TICKER_24HR",
                "EXCHANGE_INFO",
            ],
            supported_instruments=[],
            supported_markets=["CRYPTO_SPOT"],
            is_realtime=True,
            historical_available=True,
            auth_required=False,
            api_key_status="NONE_REQUIRED",
            rate_limit_desc="6000 REQUEST_WEIGHT/min per IP",
            free_plan_restrictions="Public market data only; no account/trading (signed endpoints excluded)",
            license_attribution="Binance Public API Terms",
            classification=DataClassification.ACTUAL_EXCHANGE,
            priority=1,
            rate_limit_limit=6000,
            websocket_status="AVAILABLE",
        )

    @staticmethod
    def _pair(symbol: str) -> str:
        pair = symbol.upper().replace("-", "").replace("/", "")
        if pair.endswith("USD") and not pair.endswith(("USDT", "FDUSD", "BUSD", "USDC", "TUSD")):
            pair = f"{pair}T"
        return pair

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        t0 = time.perf_counter()
        try:
            r = await client.get(f"{self.base_url}/ticker/bookTicker", params={"symbol": "BTCUSDT"})
            self._capture_rate_headers(r.headers)
            lat = (time.perf_counter() - t0) * 1000
            if r.status_code == 200 and "bidPrice" in r.json():
                self.source.last_data_timestamp_utc = datetime.now(UTC)
                return ConnectorProbeResult(SourceStatus.HEALTHY, lat, sample_count=1)
            return ConnectorProbeResult(
                _map_http_status(r.status_code), lat, f"HTTP {r.status_code}"
            )
        except Exception as exc:
            return ConnectorProbeResult(
                SourceStatus.DISCONNECTED, (time.perf_counter() - t0) * 1000, str(exc)
            )

    async def discover_symbols(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        r = await client.get(
            f"{self.base_url}/exchangeInfo",
            params={"symbolStatus": "TRADING", "permissions": "SPOT"},
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        body = r.json()
        out: list[dict[str, Any]] = []
        for s in body.get("symbols", []):
            if s.get("status") != "TRADING":
                continue
            filters = {f.get("filterType"): f for f in s.get("filters", []) if isinstance(f, dict)}
            pf = filters.get("PRICE_FILTER") or {}
            ls = filters.get("LOT_SIZE") or {}
            nt = filters.get("NOTIONAL") or filters.get("MIN_NOTIONAL") or {}
            out.append(
                {
                    "provider_id": self.source.id,
                    "market": "CRYPTO_SPOT",
                    "original_symbol": s.get("symbol", ""),
                    "normalized_symbol": s.get("symbol", ""),
                    "base_asset": s.get("baseAsset", ""),
                    "quote_asset": s.get("quoteAsset", ""),
                    "base_precision": int(s.get("baseAssetPrecision") or 8),
                    "quote_precision": int(s.get("quoteAssetPrecision") or 8),
                    "tick_size": float(pf.get("tickSize") or 0.0) or None,
                    "step_size": float(ls.get("stepSize") or 0.0) or None,
                    "min_qty": float(ls.get("minQty") or 0.0) or None,
                    "min_notional": float(nt.get("minNotional") or 0.0) or None,
                    "status": "TRADING",
                    "contract_type": "SPOT",
                    "supported_timeframes": ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"],
                    "volume_type": "EXCHANGE_BASE",
                }
            )
        self.source.discovered_symbols_count = len(out)
        self.source.supported_instruments = [x["original_symbol"] for x in out[:25]]
        return out

    async def fetch_24hr_tickers(
        self, client: httpx.AsyncClient, symbol: str | None = None
    ) -> list[dict[str, Any]]:
        params = {"symbol": self._pair(symbol)} if symbol else {}
        r = await client.get(f"{self.base_url}/ticker/24hr", params=params)
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        data = r.json()
        return [data] if isinstance(data, dict) else list(data)

    async def fetch_quote(
        self, client: httpx.AsyncClient, symbol: str, *, raise_on_error: bool = False
    ) -> NormalizedMarketRecord | None:
        pair = self._pair(symbol)
        r = await client.get(f"{self.base_url}/ticker/bookTicker", params={"symbol": pair})
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            if raise_on_error:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:180]}")
            return None
        d = r.json()
        now = datetime.now(UTC)
        self.source.last_data_timestamp_utc = now
        return NormalizedMarketRecord(
            provider_id=self.source.id,
            provider_name=self.source.name,
            original_symbol=pair,
            normalized_symbol=pair,
            event_timestamp_utc=now,
            received_timestamp_utc=now,
            data_type="QUOTE",
            classification=DataClassification.ACTUAL_EXCHANGE,
            realtime_status="REALTIME",
            quality_score=1.0,
            quality_status="VALID",
            payload={
                "bid": float(d["bidPrice"]),
                "ask": float(d["askPrice"]),
                "bid_qty": float(d["bidQty"]),
                "ask_qty": float(d["askQty"]),
                "market": "CRYPTO_SPOT",
                "exchange": "Binance Spot",
                "volume_type": "EXCHANGE_BASE",
            },
        )

    async def fetch_candles(
        self,
        client: httpx.AsyncClient,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 120,
        *,
        raise_on_error: bool = False,
    ) -> list[NormalizedMarketRecord]:
        pair = self._pair(symbol)
        r = await client.get(
            f"{self.base_url}/klines",
            params={"symbol": pair, "interval": timeframe.lower(), "limit": min(max(limit, 1), 1000)},
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            if raise_on_error:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:180]}")
            return []
        now = datetime.now(UTC)
        self.source.last_data_timestamp_utc = now
        out: list[NormalizedMarketRecord] = []
        for row in r.json():
            out.append(
                NormalizedMarketRecord(
                    provider_id=self.source.id,
                    provider_name=self.source.name,
                    original_symbol=pair,
                    normalized_symbol=pair,
                    event_timestamp_utc=datetime.fromtimestamp(row[0] / 1000, tz=UTC),
                    received_timestamp_utc=now,
                    data_type="CANDLE",
                    classification=DataClassification.ACTUAL_EXCHANGE,
                    realtime_status="REALTIME",
                    quality_score=1.0,
                    quality_status="VALID",
                    payload={
                        "open": float(row[1]),
                        "high": float(row[2]),
                        "low": float(row[3]),
                        "close": float(row[4]),
                        "volume": float(row[5]),
                        "close_time_ms": int(row[6]),
                        "quote_volume": float(row[7]),
                        "trades": int(row[8]),
                        "taker_buy_base_volume": float(row[9]),
                        "taker_buy_quote_volume": float(row[10]),
                        "volume_type": "EXCHANGE_BASE",
                    },
                )
            )
        return out

    async def fetch_recent_trades(
        self, client: httpx.AsyncClient, symbol: str, limit: int = 100
    ) -> list[dict[str, Any]]:
        pair = self._pair(symbol)
        r = await client.get(
            f"{self.base_url}/trades", params={"symbol": pair, "limit": min(max(limit, 1), 500)}
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        return list(r.json())

    async def fetch_orderbook(
        self, client: httpx.AsyncClient, symbol: str, limit: int = 20
    ) -> NormalizedMarketRecord | None:
        pair = self._pair(symbol)
        r = await client.get(
            f"{self.base_url}/depth", params={"symbol": pair, "limit": min(limit, 100)}
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return None
        d = r.json()
        now = datetime.now(UTC)
        return NormalizedMarketRecord(
            provider_id=self.source.id,
            provider_name=self.source.name,
            original_symbol=pair,
            normalized_symbol=pair,
            event_timestamp_utc=now,
            received_timestamp_utc=now,
            data_type="ORDERBOOK",
            classification=DataClassification.ACTUAL_EXCHANGE,
            realtime_status="REALTIME",
            quality_score=1.0,
            quality_status="VALID",
            payload={
                "market": "CRYPTO_SPOT",
                "exchange": "Binance Spot",
                "bids": [[float(p), float(q)] for p, q in d.get("bids", [])],
                "asks": [[float(p), float(q)] for p, q in d.get("asks", [])],
                "last_update_id": d.get("lastUpdateId"),
            },
        )


class BinanceFuturesConnector(BaseDataConnector):
    """Binance USD-M Futures PUBLIC market-data adapter.

    Signed account/order endpoints from the uploaded Account PDF (/fapi/v2/account,
    /fapi/v3/balance, /fapi/v1/income, etc.) strictly require X-MBX-APIKEY + HMAC
    signature and are NOT called without configured credentials.
    """

    def __init__(self) -> None:
        self.base_url = "https://fapi.binance.com"
        self.source = DataSourceRecord(
            id="binance_futures_public",
            name="Binance USD-M Futures Public Data",
            category="CRYPTO",
            api_url="https://fapi.binance.com/fapi/v1",
            docs_url="https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api",
            data_types=[
                "FUTURES_MARK_PRICE",
                "FUNDING_RATE",
                "OPEN_INTEREST",
                "OHLC_KLINES",
                "ORDER_BOOK_L2",
                "LONG_SHORT_RATIO",
                "TICKER_24HR",
                "EXCHANGE_INFO",
            ],
            supported_instruments=[],
            supported_markets=["CRYPTO_FUTURES"],
            is_realtime=True,
            historical_available=True,
            auth_required=False,
            api_key_status="NONE_REQUIRED",
            rate_limit_desc="2400 REQUEST_WEIGHT/min per IP (Account PDF endpoints require X-MBX-APIKEY)",
            free_plan_restrictions="Public derivatives market data only; signed account/income/order endpoints disabled without API key",
            license_attribution="Binance Futures Public API",
            classification=DataClassification.ACTUAL_EXCHANGE,
            priority=2,
            rate_limit_limit=2400,
            websocket_status="REST_FALLBACK",
        )

    @staticmethod
    def _pair(symbol: str) -> str:
        pair = symbol.upper().replace("-", "").replace("/", "")
        if pair.endswith("USD") and not pair.endswith(("USDT", "USDC", "BUSD")):
            pair = f"{pair}T"
        return pair

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        t0 = time.perf_counter()
        try:
            r = await client.get(
                f"{self.base_url}/fapi/v1/premiumIndex", params={"symbol": "BTCUSDT"}
            )
            self._capture_rate_headers(r.headers)
            lat = (time.perf_counter() - t0) * 1000
            if r.status_code == 200 and "markPrice" in r.json():
                self.source.last_data_timestamp_utc = datetime.now(UTC)
                return ConnectorProbeResult(SourceStatus.HEALTHY, lat, sample_count=1)
            return ConnectorProbeResult(
                _map_http_status(r.status_code), lat, f"HTTP {r.status_code}"
            )
        except Exception as exc:
            return ConnectorProbeResult(
                SourceStatus.DISCONNECTED, (time.perf_counter() - t0) * 1000, str(exc)
            )

    async def discover_symbols(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        r = await client.get(f"{self.base_url}/fapi/v1/exchangeInfo")
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        body = r.json()
        out: list[dict[str, Any]] = []
        for s in body.get("symbols", []):
            if s.get("status") != "TRADING":
                continue
            filters = {f.get("filterType"): f for f in s.get("filters", []) if isinstance(f, dict)}
            pf = filters.get("PRICE_FILTER") or {}
            ls = filters.get("LOT_SIZE") or {}
            nt = filters.get("MIN_NOTIONAL") or {}
            out.append(
                {
                    "provider_id": self.source.id,
                    "market": "CRYPTO_FUTURES",
                    "original_symbol": s.get("symbol", ""),
                    "normalized_symbol": s.get("symbol", ""),
                    "base_asset": s.get("baseAsset", ""),
                    "quote_asset": s.get("quoteAsset", ""),
                    "margin_asset": s.get("marginAsset", ""),
                    "base_precision": int(s.get("quantityPrecision") or 3),
                    "quote_precision": int(s.get("pricePrecision") or 2),
                    "tick_size": float(pf.get("tickSize") or 0.0) or None,
                    "step_size": float(ls.get("stepSize") or 0.0) or None,
                    "min_qty": float(ls.get("minQty") or 0.0) or None,
                    "min_notional": float(nt.get("notional") or 0.0) or None,
                    "status": "TRADING",
                    "contract_type": s.get("contractType", "PERPETUAL"),
                    "supported_timeframes": ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"],
                    "volume_type": "EXCHANGE_FUTURES_CONTRACTS",
                }
            )
        self.source.discovered_symbols_count = len(out)
        self.source.supported_instruments = [x["original_symbol"] for x in out[:25]]
        return out

    async def fetch_quote(
        self, client: httpx.AsyncClient, symbol: str, *, raise_on_error: bool = False
    ) -> NormalizedMarketRecord | None:
        pair = self._pair(symbol)
        r = await client.get(
            f"{self.base_url}/fapi/v1/ticker/bookTicker", params={"symbol": pair}
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            if raise_on_error:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:180]}")
            return None
        d = r.json()
        ts_ms = d.get("time")
        ev_ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC) if ts_ms else datetime.now(UTC)
        self.source.last_data_timestamp_utc = ev_ts
        return NormalizedMarketRecord(
            provider_id=self.source.id,
            provider_name=self.source.name,
            original_symbol=pair,
            normalized_symbol=pair,
            event_timestamp_utc=ev_ts,
            received_timestamp_utc=datetime.now(UTC),
            data_type="QUOTE",
            classification=DataClassification.ACTUAL_EXCHANGE,
            realtime_status="REALTIME",
            quality_score=1.0,
            quality_status="VALID",
            payload={
                "bid": float(d["bidPrice"]),
                "ask": float(d["askPrice"]),
                "bid_qty": float(d["bidQty"]),
                "ask_qty": float(d["askQty"]),
                "market": "CRYPTO_FUTURES",
                "exchange": "Binance USD-M Futures",
                "volume_type": "EXCHANGE_FUTURES_CONTRACTS",
            },
        )

    async def fetch_24hr_tickers(
        self, client: httpx.AsyncClient, symbol: str | None = None
    ) -> list[dict[str, Any]]:
        params = {"symbol": self._pair(symbol)} if symbol else {}
        r = await client.get(f"{self.base_url}/fapi/v1/ticker/24hr", params=params)
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        data = r.json()
        return [data] if isinstance(data, dict) else list(data)

    async def fetch_premium_index(
        self, client: httpx.AsyncClient, symbol: str | None = None
    ) -> list[dict[str, Any]]:
        params = {"symbol": self._pair(symbol)} if symbol else {}
        r = await client.get(f"{self.base_url}/fapi/v1/premiumIndex", params=params)
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        data = r.json()
        return [data] if isinstance(data, dict) else list(data)

    async def fetch_funding_history(
        self, client: httpx.AsyncClient, symbol: str, limit: int = 12
    ) -> list[dict[str, Any]]:
        r = await client.get(
            f"{self.base_url}/fapi/v1/fundingRate",
            params={"symbol": self._pair(symbol), "limit": min(max(limit, 1), 100)},
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        return list(r.json())

    async def fetch_open_interest(
        self, client: httpx.AsyncClient, symbol: str
    ) -> dict[str, Any] | None:
        r = await client.get(
            f"{self.base_url}/fapi/v1/openInterest", params={"symbol": self._pair(symbol)}
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return None
        return r.json()

    async def fetch_long_short_ratio(
        self, client: httpx.AsyncClient, symbol: str, period: str = "1h", limit: int = 6
    ) -> list[dict[str, Any]]:
        r = await client.get(
            f"{self.base_url}/futures/data/globalLongShortAccountRatio",
            params={
                "symbol": self._pair(symbol),
                "period": period,
                "limit": min(max(limit, 1), 30),
            },
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        return list(r.json())

    async def fetch_candles(
        self,
        client: httpx.AsyncClient,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 120,
        *,
        raise_on_error: bool = False,
    ) -> list[NormalizedMarketRecord]:
        pair = self._pair(symbol)
        r = await client.get(
            f"{self.base_url}/fapi/v1/klines",
            params={"symbol": pair, "interval": timeframe.lower(), "limit": min(max(limit, 1), 1500)},
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            if raise_on_error:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:180]}")
            return []
        now = datetime.now(UTC)
        self.source.last_data_timestamp_utc = now
        out: list[NormalizedMarketRecord] = []
        for row in r.json():
            out.append(
                NormalizedMarketRecord(
                    provider_id=self.source.id,
                    provider_name=self.source.name,
                    original_symbol=pair,
                    normalized_symbol=pair,
                    event_timestamp_utc=datetime.fromtimestamp(row[0] / 1000, tz=UTC),
                    received_timestamp_utc=now,
                    data_type="CANDLE",
                    classification=DataClassification.ACTUAL_EXCHANGE,
                    realtime_status="REALTIME",
                    quality_score=1.0,
                    quality_status="VALID",
                    payload={
                        "open": float(row[1]),
                        "high": float(row[2]),
                        "low": float(row[3]),
                        "close": float(row[4]),
                        "volume": float(row[5]),
                        "close_time_ms": int(row[6]),
                        "quote_volume": float(row[7]),
                        "trades": int(row[8]),
                        "taker_buy_base_volume": float(row[9]),
                        "taker_buy_quote_volume": float(row[10]),
                        "volume_type": "EXCHANGE_FUTURES_CONTRACTS",
                    },
                )
            )
        return out

    async def fetch_orderbook(
        self, client: httpx.AsyncClient, symbol: str, limit: int = 20
    ) -> NormalizedMarketRecord | None:
        pair = self._pair(symbol)
        r = await client.get(
            f"{self.base_url}/fapi/v1/depth", params={"symbol": pair, "limit": min(limit, 100)}
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return None
        d = r.json()
        now = datetime.now(UTC)
        return NormalizedMarketRecord(
            provider_id=self.source.id,
            provider_name=self.source.name,
            original_symbol=pair,
            normalized_symbol=pair,
            event_timestamp_utc=now,
            received_timestamp_utc=now,
            data_type="ORDERBOOK",
            classification=DataClassification.ACTUAL_EXCHANGE,
            realtime_status="REALTIME",
            quality_score=1.0,
            quality_status="VALID",
            payload={
                "market": "CRYPTO_FUTURES",
                "exchange": "Binance USD-M Futures",
                "bids": [[float(p), float(q)] for p, q in d.get("bids", [])],
                "asks": [[float(p), float(q)] for p, q in d.get("asks", [])],
                "last_update_id": d.get("lastUpdateId"),
            },
        )


class KrakenPublicConnector(BaseDataConnector):
    def __init__(self) -> None:
        self.base_url = "https://api.kraken.com/0/public"
        self.source = DataSourceRecord(
            id="kraken_spot_public",
            name="Kraken Spot Public REST API",
            category="CRYPTO",
            api_url="https://api.kraken.com/0/public",
            docs_url="https://docs.kraken.com/api/docs/rest-api/get-ticker-information",
            data_types=["SPOT_TICKER", "OHLC_CANDLES", "ORDER_BOOK_L2", "RECENT_TRADES"],
            supported_instruments=["XXBTZUSD", "XETHZUSD", "SOLUSD"],
            supported_markets=["CRYPTO_SPOT"],
            is_realtime=True,
            historical_available=True,
            auth_required=False,
            api_key_status="NONE_REQUIRED",
            rate_limit_desc="Public sliding counter (~1 req/sec safe)",
            free_plan_restrictions="Public endpoints only; last 720 OHLC bars",
            license_attribution="Kraken Public Market Data API",
            classification=DataClassification.ACTUAL_EXCHANGE,
            priority=2,
        )

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        t0 = time.perf_counter()
        try:
            r = await client.get(f"{self.base_url}/Ticker", params={"pair": "XBTUSD"})
            lat = (time.perf_counter() - t0) * 1000
            body = r.json() if r.status_code == 200 else {}
            if r.status_code == 200 and not body.get("error") and body.get("result"):
                return ConnectorProbeResult(SourceStatus.HEALTHY, lat, sample_count=1)
            return ConnectorProbeResult(
                _map_http_status(r.status_code), lat, f"HTTP {r.status_code}"
            )
        except Exception as exc:
            return ConnectorProbeResult(
                SourceStatus.DISCONNECTED, (time.perf_counter() - t0) * 1000, str(exc)
            )


class CoinbasePublicConnector(BaseDataConnector):
    def __init__(self) -> None:
        self.base_url = "https://api.exchange.coinbase.com"
        self.source = DataSourceRecord(
            id="coinbase_exchange_public",
            name="Coinbase Exchange Public REST API",
            category="CRYPTO",
            api_url="https://api.exchange.coinbase.com",
            docs_url="https://docs.cdp.coinbase.com/exchange/reference/exchangerestapi_getproductticker",
            data_types=["SPOT_TICKER", "OHLC_CANDLES", "ORDER_BOOK_L2"],
            supported_instruments=["BTC-USD", "ETH-USD", "SOL-USD"],
            supported_markets=["CRYPTO_SPOT"],
            is_realtime=True,
            historical_available=True,
            auth_required=False,
            api_key_status="NONE_REQUIRED",
            rate_limit_desc="~10 req/sec public IP limit",
            free_plan_restrictions="Public market data endpoints only",
            license_attribution="Coinbase Exchange Public API",
            classification=DataClassification.ACTUAL_EXCHANGE,
            priority=3,
        )

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        t0 = time.perf_counter()
        try:
            r = await client.get(f"{self.base_url}/products/BTC-USD/ticker")
            lat = (time.perf_counter() - t0) * 1000
            if r.status_code == 200 and "price" in r.json():
                return ConnectorProbeResult(SourceStatus.HEALTHY, lat, sample_count=1)
            return ConnectorProbeResult(
                _map_http_status(r.status_code), lat, f"HTTP {r.status_code}"
            )
        except Exception as exc:
            return ConnectorProbeResult(
                SourceStatus.DISCONNECTED, (time.perf_counter() - t0) * 1000, str(exc)
            )


class CoinGeckoFreeConnector(BaseDataConnector):
    def __init__(self) -> None:
        self.base_url = "https://api.coingecko.com/api/v3"
        self.source = DataSourceRecord(
            id="coingecko_free",
            name="CoinGecko Free API v3",
            category="CRYPTO",
            api_url="https://api.coingecko.com/api/v3",
            docs_url="https://docs.coingecko.com/v3.0.1/reference/introduction",
            data_types=["AGGREGATED_SPOT", "MARKET_CAP", "VOLUME_24H"],
            supported_instruments=["bitcoin", "ethereum", "solana", "ripple"],
            supported_markets=["CRYPTO_AGGREGATED"],
            is_realtime=False,
            historical_available=True,
            auth_required=False,
            api_key_status="NONE_REQUIRED",
            rate_limit_desc="Keyless ~5-15 calls/min (shared IP limit)",
            free_plan_restrictions="Aggregated delayed pricing; strict keyless rate limit",
            license_attribution="Powered by CoinGecko API",
            classification=DataClassification.AGGREGATED_DELAYED,
            priority=5,
        )

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        t0 = time.perf_counter()
        try:
            r = await client.get(
                f"{self.base_url}/simple/price",
                params={
                    "ids": "bitcoin,ethereum",
                    "vs_currencies": "usd",
                    "include_market_cap": "true",
                },
            )
            lat = (time.perf_counter() - t0) * 1000
            if r.status_code == 200 and "bitcoin" in r.json():
                return ConnectorProbeResult(SourceStatus.HEALTHY, lat, sample_count=2)
            return ConnectorProbeResult(
                _map_http_status(r.status_code), lat, f"HTTP {r.status_code}"
            )
        except Exception as exc:
            return ConnectorProbeResult(
                SourceStatus.DISCONNECTED, (time.perf_counter() - t0) * 1000, str(exc)
            )


class FrankfurterEcbConnector(BaseDataConnector):
    def __init__(self) -> None:
        self.base_url = "https://api.frankfurter.dev/v1"
        self.source = DataSourceRecord(
            id="frankfurter_ecb",
            name="Frankfurter (ECB Reference FX)",
            category="FOREX",
            api_url="https://api.frankfurter.dev/v1",
            docs_url="https://frankfurter.dev/",
            data_types=["FX_REFERENCE_RATES", "FX_HISTORICAL_DAILY"],
            supported_instruments=["EUR", "USD", "GBP", "JPY", "CHF", "AUD", "CAD", "NZD"],
            supported_markets=["FOREX_REFERENCE"],
            is_realtime=False,
            historical_available=True,
            auth_required=False,
            api_key_status="NONE_REQUIRED",
            rate_limit_desc="Unrestricted fair-use open-source API",
            free_plan_restrictions="Daily ECB reference rates (~16:00 CET); not executable quotes",
            license_attribution="European Central Bank via Frankfurter (MIT)",
            classification=DataClassification.MACRO_OFFICIAL,
            priority=4,
        )

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        t0 = time.perf_counter()
        try:
            r = await client.get(
                f"{self.base_url}/latest", params={"base": "EUR", "symbols": "USD,GBP,JPY"}
            )
            lat = (time.perf_counter() - t0) * 1000
            if r.status_code == 200 and "rates" in r.json():
                return ConnectorProbeResult(SourceStatus.HEALTHY, lat, sample_count=3)
            return ConnectorProbeResult(
                _map_http_status(r.status_code), lat, f"HTTP {r.status_code}"
            )
        except Exception as exc:
            return ConnectorProbeResult(
                SourceStatus.DISCONNECTED, (time.perf_counter() - t0) * 1000, str(exc)
            )


class OpenExchangeRatesFreeConnector(BaseDataConnector):
    def __init__(self) -> None:
        self.base_url = "https://open.er-api.com/v6"
        self.source = DataSourceRecord(
            id="open_er_api",
            name="Open ExchangeRate-API (Free)",
            category="FOREX",
            api_url="https://open.er-api.com/v6",
            docs_url="https://www.exchangerate-api.com/docs/free",
            data_types=["FX_REFERENCE_RATES"],
            supported_instruments=["USD", "EUR", "GBP", "JPY", "INR", "AUD", "CAD"],
            supported_markets=["FOREX_REFERENCE"],
            is_realtime=False,
            historical_available=False,
            auth_required=False,
            api_key_status="NONE_REQUIRED",
            rate_limit_desc="Updated once per 24h on open tier; fair-use polling",
            free_plan_restrictions="Indicative daily rates; attribution required",
            license_attribution="Rates By Exchange Rate API (https://www.exchangerate-api.com)",
            classification=DataClassification.AGGREGATED_DELAYED,
            priority=6,
        )

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        t0 = time.perf_counter()
        try:
            r = await client.get(f"{self.base_url}/latest/USD")
            lat = (time.perf_counter() - t0) * 1000
            if r.status_code == 200 and r.json().get("result") == "success":
                return ConnectorProbeResult(SourceStatus.HEALTHY, lat, sample_count=1)
            return ConnectorProbeResult(
                _map_http_status(r.status_code), lat, f"HTTP {r.status_code}"
            )
        except Exception as exc:
            return ConnectorProbeResult(
                SourceStatus.DISCONNECTED, (time.perf_counter() - t0) * 1000, str(exc)
            )


class WorldBankMacroConnector(BaseDataConnector):
    def __init__(self) -> None:
        self.base_url = "https://api.worldbank.org/v2"
        self.source = DataSourceRecord(
            id="world_bank_v2",
            name="World Bank Open Data API v2",
            category="MACRO",
            api_url="https://api.worldbank.org/v2",
            docs_url="https://datahelpdesk.worldbank.org/knowledgebase/topics/125589-developer-information",
            data_types=["GDP", "CPI_INFLATION", "UNEMPLOYMENT"],
            supported_instruments=["USA", "EMU", "GBR", "JPN", "IND"],
            supported_markets=["MACRO_ECONOMIC"],
            is_realtime=False,
            historical_available=True,
            auth_required=False,
            api_key_status="NONE_REQUIRED",
            rate_limit_desc="Open public API (polite rate limiting)",
            free_plan_restrictions="Annual macroeconomic indicators; CC-BY 4.0",
            license_attribution="World Bank Open Data (CC-BY 4.0)",
            classification=DataClassification.MACRO_OFFICIAL,
            priority=3,
        )

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        t0 = time.perf_counter()
        try:
            r = await client.get(
                f"{self.base_url}/country/USA/indicator/FP.CPI.TOTL.ZG",
                params={"format": "json", "per_page": 3},
            )
            lat = (time.perf_counter() - t0) * 1000
            if r.status_code == 200 and isinstance(r.json(), list) and len(r.json()) > 1:
                return ConnectorProbeResult(SourceStatus.HEALTHY, lat, sample_count=3)
            return ConnectorProbeResult(
                _map_http_status(r.status_code), lat, f"HTTP {r.status_code}"
            )
        except Exception as exc:
            return ConnectorProbeResult(
                SourceStatus.DISCONNECTED, (time.perf_counter() - t0) * 1000, str(exc)
            )


class GdeltNewsConnector(BaseDataConnector):
    def __init__(self) -> None:
        self.base_url = "https://api.gdeltproject.org/api/v2/doc/doc"
        self.source = DataSourceRecord(
            id="gdelt_doc_v2",
            name="GDELT Project Doc API 2.0",
            category="NEWS",
            api_url="https://api.gdeltproject.org/api/v2/doc/doc",
            docs_url="https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/",
            data_types=["GLOBAL_NEWS", "MACRO_SENTIMENT_TONE"],
            supported_instruments=["FOREX", "CRYPTO", "CENTRAL_BANKS", "GEOPOLITICS"],
            supported_markets=["GLOBAL_NEWS"],
            is_realtime=True,
            historical_available=True,
            auth_required=False,
            api_key_status="NONE_REQUIRED",
            rate_limit_desc="Updates every 15m; polite polling required",
            free_plan_restrictions="Article metadata & tone; no full article body",
            license_attribution="GDELT Project Open Data",
            classification=DataClassification.NEWS_PUBLIC,
            priority=2,
        )

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        t0 = time.perf_counter()
        try:
            r = await client.get(
                self.base_url,
                params={
                    "query": '("federal reserve" OR "inflation" OR "bitcoin") sourcelang:english',
                    "mode": "artlist",
                    "maxrecords": 5,
                    "format": "json",
                    "timespan": "24h",
                },
            )
            lat = (time.perf_counter() - t0) * 1000
            if r.status_code == 200 and "articles" in r.json():
                return ConnectorProbeResult(
                    SourceStatus.HEALTHY, lat, sample_count=len(r.json().get("articles", []))
                )
            return ConnectorProbeResult(
                _map_http_status(r.status_code), lat, f"HTTP {r.status_code}"
            )
        except Exception as exc:
            return ConnectorProbeResult(
                SourceStatus.DISCONNECTED, (time.perf_counter() - t0) * 1000, str(exc)
            )


class FredPublicCsvConnector(BaseDataConnector):
    def __init__(self) -> None:
        self.base_url = "https://fred.stlouisfed.org/graph/fredgraph.csv"
        self.source = DataSourceRecord(
            id="fred_stlouisfed_public",
            name="FRED (St. Louis Fed) Public Series",
            category="MACRO",
            api_url="https://fred.stlouisfed.org/graph/fredgraph.csv",
            docs_url="https://fred.stlouisfed.org/docs/api/fred/",
            data_types=["FED_FUNDS_RATE", "TREASURY_YIELDS", "CPI", "DOLLAR_INDEX"],
            supported_instruments=["DFF", "DGS10", "CPIAUCSL", "DTWEXBGS"],
            supported_markets=["MACRO_ECONOMIC"],
            is_realtime=False,
            historical_available=True,
            auth_required=False,
            api_key_status="NONE_REQUIRED",
            rate_limit_desc="Polite daily/hourly CSV series fetch",
            free_plan_restrictions="JSON API requires free key; public CSV graph series keyless",
            license_attribution="Federal Reserve Bank of St. Louis (FRED)",
            classification=DataClassification.MACRO_OFFICIAL,
            priority=2,
        )

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        t0 = time.perf_counter()
        try:
            r = await client.get(self.base_url, params={"id": "DFF"})
            lat = (time.perf_counter() - t0) * 1000
            if (
                r.status_code == 200
                and "observation_date" in r.text[:100].lower()
                or "DATE" in r.text[:50]
            ):
                return ConnectorProbeResult(SourceStatus.HEALTHY, lat, sample_count=1)
            return ConnectorProbeResult(
                _map_http_status(r.status_code), lat, f"HTTP {r.status_code}"
            )
        except Exception as exc:
            return ConnectorProbeResult(
                SourceStatus.DISCONNECTED, (time.perf_counter() - t0) * 1000, str(exc)
            )


class BiquoteMarketDataConnector(BaseDataConnector):
    """Keyless biquote.io REST adapter (Forex/Metals/Indices/Crypto CFD + Economic Calendar).

    External third-party MT5-over-HTTP read-only feed (NOT user's MT5 broker terminal).
    Enforces: repeated `symbols` query params, mid price for FX/CFD (last & volume=0),
    oldest-first OHLC sorting, rolling window caps, and null-preserving calendar fields.
    """

    _TF_MAP = {
        "M1": "1m",
        "M5": "5m",
        "M15": "15m",
        "M30": "30m",
        "H1": "1h",
        "H4": "4h",
        "D1": "1d",
        "1M": "1m",
        "5M": "5m",
        "15M": "15m",
        "30M": "30m",
        "1H": "1h",
        "4H": "4h",
        "1D": "1d",
    }

    def __init__(self) -> None:
        self.base_url = "https://biquote.io"
        self.hub_url = "https://biquote.io/hubs/tick"
        self.source = DataSourceRecord(
            id="biquote_market_data",
            name="biquote.io Market Data & Economic Calendar",
            category="FOREX",
            api_url="https://biquote.io/api",
            docs_url="https://api.biquote.io/docs/",
            data_types=[
                "FX_QUOTES",
                "OHLC_CANDLES",
                "MARKET_STATS",
                "ECONOMIC_CALENDAR",
                "MARKET_NEWS",
            ],
            supported_instruments=[],
            supported_markets=["FOREX", "METALS", "INDICES", "CRYPTO_CFD", "ECONOMIC_CALENDAR"],
            is_realtime=True,
            historical_available=True,
            auth_required=False,
            api_key_status="NONE_REQUIRED",
            rate_limit_desc="15,000 req/min/IP (SignalR hub unmetered)",
            free_plan_restrictions=(
                "Read-only third-party MT5 feed (not user broker execution); "
                "OHLC rolling window 168-500 bars; FX volume=0 (tickVolume only)"
            ),
            license_attribution="biquote.io Public API",
            classification=DataClassification.AGGREGATED_DELAYED,
            priority=2,
            rate_limit_limit=15000,
            websocket_status="SIGNALR_HUB_AVAILABLE",
        )

    @staticmethod
    def _parse_ts(ts_str: str | None) -> datetime | None:
        if not ts_str:
            return None
        try:
            return datetime.fromisoformat(str(ts_str).replace("Z", "+00:00")).astimezone(UTC)
        except Exception:
            return None

    async def probe_health(self, client: httpx.AsyncClient) -> ConnectorProbeResult:
        t0 = time.perf_counter()
        try:
            r = await client.get(f"{self.base_url}/health")
            self._capture_rate_headers(r.headers)
            lat = (time.perf_counter() - t0) * 1000
            if r.status_code == 200 and str(r.json().get("status", "")).lower() == "healthy":
                self.source.last_data_timestamp_utc = self._parse_ts(r.json().get("timestamp"))
                return ConnectorProbeResult(SourceStatus.HEALTHY, lat, sample_count=1)
            return ConnectorProbeResult(
                _map_http_status(r.status_code), lat, f"HTTP {r.status_code}"
            )
        except Exception as exc:
            return ConnectorProbeResult(
                SourceStatus.DISCONNECTED, (time.perf_counter() - t0) * 1000, str(exc)
            )

    async def discover_symbols(
        self, client: httpx.AsyncClient, quoted_within_days: int = 7
    ) -> list[dict[str, Any]]:
        r = await client.get(
            f"{self.base_url}/api/symbols", params={"quotedWithinDays": quoted_within_days}
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        rows = r.json()
        if not isinstance(rows, list):
            return []
        out: list[dict[str, Any]] = []
        for s in rows:
            t_raw = str(s.get("type") or "Forex").upper()
            if "CRYPTO" in t_raw:
                market = "CRYPTO_CFD"
            elif "FOREX" in t_raw:
                market = "FOREX"
            elif "COMMOD" in t_raw or "METAL" in t_raw:
                market = "METALS"
            elif "INDEX" in t_raw:
                market = "INDICES"
            else:
                market = t_raw
            out.append(
                {
                    "provider_id": self.source.id,
                    "market": market,
                    "original_symbol": str(s.get("name") or ""),
                    "normalized_symbol": str(s.get("name") or "").upper(),
                    "description": str(s.get("description") or ""),
                    "base_asset": str(s.get("name") or "")[:3] if market == "FOREX" else "",
                    "quote_asset": str(s.get("currency") or ""),
                    "base_precision": int(s.get("digits") or 5),
                    "quote_precision": int(s.get("digits") or 5),
                    "tick_size": float(s.get("tickSize") or 0.0) or None,
                    "contract_size": float(s.get("contractSize") or 0.0) or None,
                    "status": "ACTIVE_7D",
                    "contract_type": str(s.get("type") or ""),
                    "upstream_source": str(s.get("source") or ""),
                    "supported_timeframes": ["1m", "5m", "15m", "30m", "1h", "4h", "1d"],
                    "volume_type": "TICK_VOLUME",
                }
            )
        self.source.discovered_symbols_count = len(out)
        self.source.supported_instruments = [x["original_symbol"] for x in out[:25]]
        return out

    async def fetch_quote(
        self, client: httpx.AsyncClient, symbol: str, *, raise_on_error: bool = False
    ) -> NormalizedMarketRecord | None:
        sym = symbol.upper().replace("/", "").replace("-", "")
        r = await client.get(f"{self.base_url}/api/{sym}")
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            if raise_on_error:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:180]}")
            return None
        d = r.json()
        return self._quote_to_record(sym, d)

    async def fetch_batch_quotes(
        self, client: httpx.AsyncClient, symbols: list[str]
    ) -> dict[str, NormalizedMarketRecord]:
        out: dict[str, NormalizedMarketRecord] = {}
        clean = [s.upper().replace("/", "").replace("-", "") for s in symbols if s]
        for i in range(0, len(clean), 100):
            chunk = clean[i : i + 100]
            # Repeated symbols param per PDF doc (comma-separated is NOT supported)
            params = [("symbols", s) for s in chunk]
            r = await client.get(f"{self.base_url}/api/latest", params=params)
            self._capture_rate_headers(r.headers)
            if r.status_code != 200:
                continue
            body = r.json()
            if isinstance(body, dict):
                for sym, d in body.items():
                    if isinstance(d, dict):
                        out[sym.upper()] = self._quote_to_record(sym.upper(), d)
        return out

    def _quote_to_record(self, sym: str, d: dict[str, Any]) -> NormalizedMarketRecord:
        now = datetime.now(UTC)
        ts = self._parse_ts(d.get("timestamp")) or now
        age_sec = max(0.0, (now - ts).total_seconds())
        bid = float(d.get("bid") or 0.0)
        ask = float(d.get("ask") or 0.0)
        mid = float(d.get("mid") or ((bid + ask) / 2.0 if bid > 0 and ask > 0 else 0.0))
        spread = float(d.get("spread") if d.get("spread") is not None else max(0.0, ask - bid))
        raw_state = str(d.get("marketState") or "").lower()
        is_closed = raw_state == "closed" or age_sec > 300.0
        q_status = "STALE" if is_closed else "VALID"
        self.source.last_data_timestamp_utc = ts
        return NormalizedMarketRecord(
            provider_id=self.source.id,
            provider_name=self.source.name,
            original_symbol=str(d.get("symbol") or sym),
            normalized_symbol=sym,
            event_timestamp_utc=ts,
            received_timestamp_utc=now,
            data_type="QUOTE",
            classification=DataClassification.AGGREGATED_DELAYED,
            realtime_status="DELAYED" if is_closed else "REALTIME",
            quality_score=0.5 if is_closed else 0.95,
            quality_status=q_status,
            payload={
                "bid": bid,
                "ask": ask,
                "mid": mid,
                "spread": round(spread, 8),
                "last": float(d.get("last") or 0.0),
                "volume": float(d.get("volume") or 0.0),
                "volume_type": "UNAVAILABLE_FX_ZERO",
                "high": d.get("high"),
                "low": d.get("low"),
                "day_diff_pct": d.get("dayDiffPercent"),
                "exchange": d.get("exchange"),
                "upstream_source": d.get("source"),
                "original_timestamp": d.get("timestamp"),
                "market_state": "CLOSED" if is_closed else "OPEN",
                "freshness_seconds": round(age_sec, 1),
            },
        )

    async def fetch_candles(
        self,
        client: httpx.AsyncClient,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 180,
        *,
        raise_on_error: bool = False,
    ) -> list[NormalizedMarketRecord]:
        sym = symbol.upper().replace("/", "").replace("-", "")
        interval = self._TF_MAP.get(timeframe.upper(), timeframe.lower())
        r = await client.get(
            f"{self.base_url}/api/{sym}/ohlc",
            params={"interval": interval, "limit": min(max(limit, 1), 1000)},
        )
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            if raise_on_error:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:180]}")
            return []
        body = r.json()
        bars = body.get("bars", []) if isinstance(body, dict) else []
        now = datetime.now(UTC)
        # PDF rule: bars arrive newest-first -> sort ascending by openTime!
        parsed: list[tuple[datetime, dict[str, Any]]] = []
        for b in bars:
            ts = self._parse_ts(b.get("openTime"))
            if ts is not None:
                parsed.append((ts, b))
        parsed.sort(key=lambda x: x[0])
        out: list[NormalizedMarketRecord] = []
        for ts, b in parsed:
            out.append(
                NormalizedMarketRecord(
                    provider_id=self.source.id,
                    provider_name=self.source.name,
                    original_symbol=sym,
                    normalized_symbol=sym,
                    event_timestamp_utc=ts,
                    received_timestamp_utc=now,
                    data_type="CANDLE",
                    classification=DataClassification.AGGREGATED_DELAYED,
                    realtime_status="REALTIME",
                    quality_score=0.9 if not b.get("backfilled") else 0.75,
                    quality_status="VALID",
                    payload={
                        "open": float(b["open"]),
                        "high": float(b["high"]),
                        "low": float(b["low"]),
                        "close": float(b["close"]),
                        "volume": float(b.get("tickVolume") or 0),
                        "tick_volume": int(b.get("tickVolume") or 0),
                        "real_volume": None if int(b.get("volume") or 0) == 0 else int(b["volume"]),
                        "volume_type": "TICK_VOLUME",
                        "is_open": bool(b.get("isOpen", False)),
                        "backfilled": bool(b.get("backfilled", False)),
                    },
                )
            )
        return out

    async def fetch_market_stats(self, client: httpx.AsyncClient) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, path in (
            ("gainers", "/api/market/gainers"),
            ("losers", "/api/market/losers"),
            ("most_active", "/api/market/most-active"),
            ("summary", "/api/market/summary"),
        ):
            try:
                r = await client.get(f"{self.base_url}{path}")
                self._capture_rate_headers(r.headers)
                if r.status_code == 200:
                    out[key] = r.json()
            except Exception:
                pass
        return out

    async def fetch_calendar_countries(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        r = await client.get(f"{self.base_url}/api/calendar/countries")
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        data = r.json()
        return list(data) if isinstance(data, list) else []

    async def fetch_calendar_events(
        self,
        client: httpx.AsyncClient,
        *,
        from_iso: str | None = None,
        to_iso: str | None = None,
        countries: str | None = None,
        importance: str | None = None,
        event_type: str | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, str] = {}
        if from_iso:
            params["from"] = from_iso
        if to_iso:
            params["to"] = to_iso
        if countries:
            params["countries"] = countries
        if importance:
            params["importance"] = importance
        if event_type:
            params["type"] = event_type
        r = await client.get(f"{self.base_url}/api/calendar", params=params)
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        data = r.json()
        return list(data) if isinstance(data, list) else []

    async def fetch_calendar_upcoming(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        r = await client.get(f"{self.base_url}/api/calendar/upcoming")
        self._capture_rate_headers(r.headers)
        if r.status_code != 200:
            return []
        data = r.json()
        return list(data) if isinstance(data, list) else []
