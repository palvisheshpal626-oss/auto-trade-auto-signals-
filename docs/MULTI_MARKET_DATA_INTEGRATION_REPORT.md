# Multi-Market Data Integration Report

**Date:** 2026-12-20  
**Project:** `E:\AI tool for tr`  
**Mode:** Read-Only External Market Data + `MT5_DEMO` (`allow_live_execution = false`)

---

## 1. Integrated Providers & Endpoints Actually Used

| Provider ID | Market(s) | Base URL | Endpoints Used | Auth | Verified Status |
|---|---|---|---|---|---|
| `binance_spot_public` | `CRYPTO_SPOT` | `https://data-api.binance.vision/api/v3` | `/exchangeInfo?symbolStatus=TRADING&permissions=SPOT`, `/ticker/24hr`, `/ticker/bookTicker`, `/klines`, `/depth`, `/trades` + WS `wss://data-stream.binance.vision/ws/!miniTicker@arr` | None | `HEALTHY` (WS `CONNECTED`, `591` symbols streaming) |
| `binance_futures_public` | `CRYPTO_FUTURES` | `https://fapi.binance.com` | `/fapi/v1/exchangeInfo`, `/fapi/v1/ticker/24hr`, `/fapi/v1/ticker/bookTicker`, `/fapi/v1/premiumIndex`, `/fapi/v1/fundingRate`, `/fapi/v1/openInterest`, `/fapi/v1/klines`, `/fapi/v1/depth`, `/futures/data/globalLongShortAccountRatio` | None *(Doc #2 Account endpoints remain disabled — HTTP 401 without `X-MBX-APIKEY`)* | `HEALTHY` (`REST_FALLBACK`; `fstream` WS timed out) |
| `biquote_market_data` | `FOREX`, `METALS`, `INDICES`, `CRYPTO_CFD`, `ECONOMIC_CALENDAR` | `https://biquote.io` | `/health`, `/api/symbols?quotedWithinDays=7`, `/api/{symbol}`, `/api/latest` (repeated `symbols` param), `/api/{symbol}/ohlc`, `/api/market/*`, `/api/calendar`, `/api/calendar/upcoming`, `/api/calendar/countries` | None (`15,000 req/min/IP`) | `HEALTHY` (SignalR hub available; REST batch active) |
| `mt5_broker_terminal` | `MT5_BROKER` | `ipc://MetaTrader5` | Existing local MT5 IPC (`MetaQuotes-Demo`, `5060453829`) | Local Terminal | `HEALTHY` (Authoritative for DEMO execution & account sync) |

Additional existing providers probed in `DataIntelligenceEngine`: Kraken, Coinbase, CoinGecko, Frankfurter (ECB), OpenExchangeRates, World Bank, FRED CSV (`11` total healthy across all 12 registered providers; `1` disconnected: `GDELT Project Doc API 2.0`).

---

## 2. Files Added / Modified

- `backend/app/data_intelligence/models.py` — Added rate-limit, weight, discovered count, WS status, and last-data timestamp fields to `DataSourceRecord`.
- `backend/app/data_intelligence/connectors.py` — Upgraded `BinancePublicConnector`, `BinanceFuturesConnector`, and added `BiquoteMarketDataConnector`.
- `backend/app/data_intelligence/multi_market.py` — New unified `MultiMarketIntelligenceEngine`, `UnifiedMarketRecord`, `ScanGroupState`, pure TA/SMC analysis, Crypto/Forex intelligence, opportunity ranking, Binance Spot WS streamer, and SQLite persistence (`mm_*` tables).
- `backend/app/data_intelligence/engine.py` — Registered `BiquoteMarketDataConnector` and wired `MultiMarketIntelligenceEngine` lifecycle + 5-min refresh loop.
- `backend/app/main.py` — Passed `sqlite_store` and `news_macro_engine` into `DataIntelligenceEngine`.
- `backend/app/api/data_intelligence_routes.py` — Added `/api/v1/data-intelligence/multi-market/*` endpoints.
- `backend/app/intelligence/news_macro/models.py`, `calendar_engine.py`, `engine.py`, `api/news_calendar_routes.py` — Wired live keyless biquote Economic Calendar sync (`POST /api/v1/calendar/sync`, `GET /api/v1/calendar/countries`).
- `backend/app/voice/intelligence.py` — Added live multi-market MOTI query routing & `*USDT` symbol detection.
- `frontend/src/app/data-intelligence/page.tsx` & `frontend/src/app/news/page.tsx` — Multi-market overview, scanner groups, inline MTF analysis, crypto/forex panels, opportunity feed, provider rate-limits, and calendar sync integration.
- `backend/tests/test_multi_market_intelligence.py` — Unit + live read-only public API regression suite.

---

## 3. Data Normalization & Source Integrity

Every external record carries `provider`, `market`, `instrument`, `original_symbol`, `normalized_symbol`, `data_type`, `bid`, `ask`, `mid`, `last_price`, `spread`, `change_24h_pct`, `volume`, `volume_type` (`EXCHANGE_BASE`, `EXCHANGE_FUTURES_CONTRACTS`, `TICK_VOLUME`, or `UNAVAILABLE`), `timestamp_utc`, `original_timestamp`, `timezone`, `timeframe`, `source_status`, `freshness_seconds`, `market_state`, `data_quality`, and `metadata`.

- Spot and Futures quotes/volumes are strictly separated.
- biquote FX quotes use `mid` (`last_price = None`, `volume = None`, `volume_type = "UNAVAILABLE"`), and weekend quotes are explicitly tagged `market_state = "CLOSED"`, `data_quality = "STALE"`.
- Historical bars from biquote are sorted ascending (`oldest-first`) before indicator computation.
- Existing `MT5_DEMO` execution, `mt5_synced_deals` (`27`), and `m19_trades` (`16`) remain completely untouched.

---

## 4. SQLite Persistence Verified (`E:\AI tool for tr\data\sqlite\trading_system.db`)

| Table | Row Count (`2026-12-20`) |
|---|---:|
| `mm_provider_health` | `12` |
| `mm_instruments` | `2,916` (`1,393` Spot + `828` Futures + `695` biquote) |
| `mm_scan_cycles` | `6` |
| `mm_scan_results` | `260` |
| `mm_analysis_snapshots` | `8` |
| `mm_opportunities` | `8` |
| `m10_economic_events` | `200` |
| `mt5_synced_deals` (preserved) | `27` |
| `m19_trades` (preserved) | `16` |
