# Chart Provider Routing Repair Report

**Date:** 2026-12-20  
**Project:** `E:\AI tool for tr`

---

## 1. New Shared Resolver (`backend/app/market_data/provider_resolver.py`)

Added one authoritative async resolver shared by M01 market endpoints and M03–M08 analysis endpoints:

- `resolve_instrument_provider(services, symbol, provider=None, market=None)`:
  - Strictly honors explicit `provider` (`binance_spot_public`, `binance_futures_public`, `biquote_market_data`, `mt5_broker_terminal`) with zero silent fallback to MT5.
  - Rejects unknown providers with `ProviderDataError(status_code=422, data_state="SYMBOL_UNSUPPORTED")`.
  - When `provider` is omitted, checks cached MT5 catalog (`_catalog`), then external discovered catalogs (`CRYPTO_SPOT`, `CRYPTO_FUTURES`, `FOREX_BIQUOTE`), then safe cold-start suffix heuristics (`USDT`/`USDC`/`FDUSD`/`BUSD` -> `binance_spot_public`; 6-letter alpha FX -> `biquote_market_data`).
  - Routes broker-suffixed symbols (e.g., `EURUSD.a`) when MT5 is disconnected to `mt5_broker_terminal` so callers receive honest `PROVIDER_DISCONNECTED` instead of a spurious 404.
- `resolve_candles_async(...)`:
  - Validates `timeframe` against `SUPPORTED_TIMEFRAMES` (`422` otherwise) and rejects `W1` on `biquote_market_data` (`422`, explicit supported list).
  - Calls external connectors with `raise_on_error=True`, mapping upstream failures to HTTP `404`/`429`/`502` with structured detail (`provider`, `symbol`, `timeframe`, `data_state`, `error`).
  - Normalizes OHLCV to UTC, deduplicates by timestamp, sorts ascending, rejects invalid OHLC (`high < max(open,close,low)`, `low > min(open,close,high)`, non-positive prices), detects gaps without synthetic gap-filling, and classifies `data_state` (`HISTORICAL_DATA_READY`, `MARKET_CLOSED`, `STALE_DATA`, `NO_HISTORICAL_DATA`, `PROVIDER_DISCONNECTED`).
- `resolve_tick_async(...)`:
  - Strictly queries the resolved provider, reports `transport` (`WS_AND_REST` vs `REST_FALLBACK`), `ws_instrument_streaming`, `execution_eligible` (`True` only for `mt5_broker_terminal`), and `freshness_seconds`.

---

## 2. Backend Files Updated

1. `backend/app/data_intelligence/connectors.py` — added optional `raise_on_error: bool = False` to `fetch_quote` and `fetch_candles` on `BinancePublicConnector`, `BinanceFuturesConnector`, and `BiquoteMarketDataConnector`.
2. `backend/app/api/market_routes.py` — wired `resolve_candles_async` & `resolve_tick_async`; upgraded `/ws/market-data` to accept `provider` and stream instrument-specific Binance Spot ticks from `multi_market._ws_prices` (with `event_time_ms` deduplication), report honest `REST_FALLBACK` for `binance_futures_public`/`biquote_market_data`, and tag MT5 ticks with `provider: "mt5_broker_terminal"`.
3. `backend/app/api/analysis_routes.py` — added `provider` & `market` params and full provenance metadata (`symbol`, `original_symbol`, `timeframe`, `provider`, `provider_label`, `market`, `volume_type`, `data_state`, `latest_timestamp_utc`, `freshness_seconds`, `execution_eligible`, `valid_count`, `gaps`, `error`) to `overview`, `indicators`, `candlestick-patterns`, `chart-patterns`, `support-resistance`, `fibonacci`, `multi-timeframe`, `chart-data`, `annotations`, `feature-dictionary`, `calculate`, and `snapshot`.
4. `backend/app/api/smc_routes.py` — added `provider` & `market` via `_resolve_smc` across all SMC & Price Action endpoints (`overview`, `multi-timeframe`, `analyze`, `structure`, `swings`, `bos`, `choch`, `mss`, `order-blocks`, `fvg`, `ifvg`, `liquidity`, `sweeps`, `premium-discount`, `breaker-blocks`, `mitigation-blocks`, `inducement`, `displacement`, `session-ranges`, `zones`).
5. `backend/app/api/order_flow_routes.py` — added `provider` & `market` via `_resolve_of` across order-flow endpoints (`overview`, `analyze`, `aggressor`, `delta`, `cvd`, `volume-profile`, `poc`, `footprint`, `imbalances`, `absorption`, `divergence`, `multi-timeframe`, `data-quality`); passes `ticks=[]` for non-MT5 providers so external Crypto/Forex never pulls MT5 tick history.
6. `backend/app/intelligence/chart_ta/engine.py` — replaced hardcoded `"using MT5 tick_volume"` message with `"using provider tick_volume"`.

---

## 3. Error Propagation Verification (Live HTTP Responses)

| Test Case | HTTP Status | Response Detail (exact prefix) |
|---|---|---|
| `GET /api/v1/market/candles/EURUSD?provider=biquote_market_data&timeframe=W1&count=10` | `422` | `{"detail": {"provider": "biquote_market_data", "symbol": "EURUSD", "timeframe": "W1", "data_state": "SYMBOL_UNSUPPORTED", "error": "Timeframe 'W1' is not supported by provider 'biq..."}}` |
| `GET /api/v1/market/candles/BTCUSDT?provider=bogus_exchange&timeframe=M15&count=10` | `422` | `{"detail": {"provider": "bogus_exchange", "symbol": "BTCUSDT", "timeframe": null, "data_state": "SYMBOL_UNSUPPORTED", "error": "Unsupported provider 'bogus_exchange'. Valid: ['bina..."}}` |
| `GET /api/v1/market/candles/ZZZZFAKEUSDT?provider=binance_spot_public&timeframe=M15&count=10` | `404` | `{"detail": {"provider": "binance_spot_public", "symbol": "ZZZZFAKEUSDT", "timeframe": "M15", "data_state": "SYMBOL_UNSUPPORTED", "error": "binance_spot_public candle fetch failed f..."}}` |
| `GET /api/v1/market/candles/BTCUSDT?provider=binance_spot_public&timeframe=M99&count=10` | `422` | `{"detail": {"provider": "binance_spot_public", "symbol": "BTCUSDT", "timeframe": "M99", "data_state": "SYMBOL_UNSUPPORTED", "error": "Unsupported timeframe 'M99'. Valid: ['M1', 'M2..."}}` |
