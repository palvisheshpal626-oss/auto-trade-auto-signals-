# Multi-Market API Documentation Analysis

**Date:** 2026-12-20  
**Project:** `E:\AI tool for tr`  
**Source Folder:** `E:\AI tool for tr\docs`  
**Purpose:** Baseline technical audit of all 6 external API documentation PDFs (plus 1 internal project user guide) before modifying any M01–M24 code.

---

## 1. Exact PDF Inventory in `E:\AI tool for tr\docs`

| # | Exact Filename | Pages | Size (bytes) | Category |
|---|---|---:|---:|---|
| 1 | `General - Spot REST API _ Binance Developer Docs.pdf` | 14 | 1,825,291 | External API (Binance Spot — General endpoints only) |
| 2 | `Account - Futures (USDⓈ-M) REST API _ Binance Developer Docs.pdf` | 65 | 6,427,824 | External API (Binance USDⓈ-M Futures — Signed Account endpoints only) |
| 3 | `Free Economic Calendar API — 54 Countries, JSON, No Key _ biquote.pdf` | 3 | 398,315 | External API (biquote Economic Calendar Guide) |
| 4 | `Free Forex API for Python — Live Rates, No API Key _ biquote.pdf` | 4 | 419,275 | External API (biquote Python Forex Guide) |
| 5 | `Free Market Data API Reference — Forex, Gold, Crypto, No Key _ biquote.pdf` | 14 | 1,148,647 | External API (biquote Full Reference + SignalR + Demo Simulator) |
| 6 | `MetaTrader 5 Data as a REST API — Free MT5 Feed Over HTTP _ biquote.pdf` | 3 | 419,442 | External API (biquote Architecture Overview — MT5-over-HTTP feed) |
| 7 | `AI_Trading_Software_Complete_Build_Installation_User_Guide.pdf` | 11 | 995,659 | Internal Project Guide (not an external market-data API) |

---

## 2. Detailed Analysis by API Document

### 2.1 `General - Spot REST API _ Binance Developer Docs.pdf`
- **Provider:** Binance (`https://api.binance.com`; public mirror `https://data-api.binance.vision/api/v3` already used by `BinancePublicConnector` and tested live).
- **Important Scope Note:** This PDF covers **only** the Spot REST **General** section (connectivity, time, exchange info, execution rules). It does **not** contain the Market Data section (`/ticker/*`, `/klines`, `/depth`, `/trades`), nor WebSocket streams. Those public market-data endpoints were independently tested live (HTTP 200) on `2026-12-20`.
- **Documented Endpoints in PDF:**
  - `GET /api/v3/exchangeInfo` — IP weight `20`. Params: `symbol`, `symbols[]`, `permissions[]` (`SPOT`, `MARGIN`, `LEVERAGED`, `TRD_GRP_*`), `showPermissionSets` (default `true`), `symbolStatus` (`TRADING`, `HALT`, `BREAK`, `CANCEL_ONLY`). Returns `timezone`, `serverTime`, `rateLimits` (`REQUEST_WEIGHT`: `6000`/1m example; `ORDERS`: `50`/10s example), `exchangeFilters`, `symbols[]` (`baseAsset`, `quoteAsset`, `baseAssetPrecision`, `quoteAssetPrecision`, `orderTypes`, `isSpotTradingAllowed`, `filters[]` incl. `PRICE_FILTER`, `LOT_SIZE`, `MIN_NOTIONAL`, `NOTIONAL`, `MARKET_LOT_SIZE`, `PERCENT_PRICE_BY_SIDE`). Cannot combine `permissions` or `symbolStatus` with `symbol`/`symbols`.
  - `GET /api/v3/executionRules` — IP weight: `2` (`symbol`), `2/symbol` capped at `40` (`symbols`), `40` (`symbolStatus` or none). Returns `symbolRules[]` (`PRICE_RANGE` bid/ask limit multipliers).
  - `GET /api/v3/ping` — IP weight `1`. Returns `{}` (HTTP 200).
  - `GET /api/v3/time` — IP weight `1`. Returns `{"serverTime": int64_ms}`.
- **Authentication:** None required for the 4 General endpoints.
- **Trading Execution / Account History:** Not covered in this PDF (requires signed API keys on `/api/v3/order` etc., not enabled).
- **Live Read-Only Verification (`2026-12-20`):**
  - `api.binance.com/api/v3/ping` → HTTP 200 (`587.1ms`, `x-mbx-used-weight-1m: 1`).
  - `api.binance.com/api/v3/time` → HTTP 200 (`282.8ms`, `x-mbx-used-weight-1m: 2`).
  - `data-api.binance.vision/api/v3/exchangeInfo?symbolStatus=TRADING&permissions=SPOT` → HTTP 200 (`1623.4ms`, **`1,393` TRADING SPOT symbols**, `REQUEST_WEIGHT` limit `6000`/min).
  - Additional public market-data endpoints verified live on `data-api.binance.vision/api/v3`: `/ticker/24hr` (`222.5ms`), `/ticker/bookTicker` (`246.1ms`), `/klines` (`237.4ms`), `/depth` (`234.6ms`), `/trades` (`247.7ms`).
- **Suitability:** Primary authoritative source for **Crypto Spot** dynamic discovery, specs, live quotes, historical OHLCV, real exchange volume, trade tape, and L2 order book. Read-only only.

### 2.2 `Account - Futures (USDⓈ-M) REST API _ Binance Developer Docs.pdf`
- **Provider:** Binance USDⓈ-M Futures (`https://fapi.binance.com`).
- **Critical Scope Note:** All 65 pages document **signed Account (`USER_DATA` / `TRADE`) endpoints requiring `X-MBX-APIKEY` + HMAC signature + `timestamp` (ms) + optional `recvWindow` (max `60000`)**. None of these endpoints are keyless or usable without a user API key. Live no-auth call to `GET /fapi/v2/account` returned HTTP `401` (`{"code":-2014,"msg":"API-key format invalid."}`).
- **Documented Endpoints in PDF:**
  - `GET /fapi/v2/account` (weight `5`, `USER_DATA`) & `GET /fapi/v3/account` (weight `5`, `USER_DATA`): margins, wallet/available balances, unrealized PnL, positions, multi-assets mode.
  - `GET /fapi/v2/balance` (weight `5`, `USER_DATA`) & `GET /fapi/v3/balance` (weight `5`, `USER_DATA`).
  - `GET /fapi/v1/accountConfig` (weight `5`, `USER_DATA`): `feeTier`, `dualSidePosition`, `multiAssetsMargin`.
  - `GET /fapi/v1/apiTradingStatus` (weight `1` symbol / `10` all, `USER_DATA`): UFR/TMV quantitative rules indicators.
  - `GET /fapi/v1/feeBurn` (weight `30`, `USER_DATA`) & `POST /fapi/v1/feeBurn` (weight `1`, `TRADE` — mutates BNB burn setting).
  - `GET /fapi/v1/multiAssetsMargin` (weight `30`, `USER_DATA`) & `GET /fapi/v1/positionSide/dual` (weight `30`, `USER_DATA`).
  - `GET /fapi/v1/order/asyn` (weight `1000`, `10 req/month`, max 1yr) + `/order/asyn/id` (weight `10`, 7-day link expiry).
  - `GET /fapi/v1/trade/asyn` (weight `1000`, `5 req/month`, max 1yr) + `/trade/asyn/id` (weight `10`).
  - `GET /fapi/v1/income/asyn` (weight `1000`, `100 req/month` shared USDⓈ-M + COIN-M, max 1yr) + `/income/asyn/id` (weight `10`).
  - `GET /fapi/v1/income` (weight `30`, `limit` max `1000`, default `100`, default last 7d, retention **3 months**): `TRANSFER`, `REALIZED_PNL`, `FUNDING_FEE`, `COMMISSION`, etc.
  - `GET /fapi/v1/leverageBracket` (weight `1`), `GET /fapi/v1/rateLimit/order` (weight `1`), `GET /fapi/v1/symbolConfig` (weight `5`), `GET /fapi/v1/commissionRate` (weight `20`, required `symbol`).
- **Limitations & Security:** We do **not** have Binance API keys configured and must **not** invent a keyless bypass for signed endpoints. Those endpoints remain documented as `AUTH_REQUIRED` (future optional read-only account sync if user ever adds keys).
- **Separate Public Futures Market-Data Endpoints Verified Live (`2026-12-20`, outside the Account PDF):**
  - `GET /fapi/v1/exchangeInfo` → HTTP 200 (`1299.9ms`, **`977` symbols**, `REQUEST_WEIGHT` limit `2400`/min).
  - `GET /fapi/v1/premiumIndex?symbol=BTCUSDT` → HTTP 200 (`287.2ms`, `markPrice`, `indexPrice`, `lastFundingRate`, `nextFundingTime`).
  - `GET /fapi/v1/fundingRate?symbol=BTCUSDT&limit=3` → HTTP 200 (`229.9ms`).
  - `GET /fapi/v1/openInterest?symbol=BTCUSDT` → HTTP 200 (`253.3ms`).
  - `GET /fapi/v1/ticker/24hr?symbol=BTCUSDT` → HTTP 200 (`283.8ms`).
  - `GET /fapi/v1/klines?symbol=BTCUSDT&interval=1h&limit=5` → HTTP 200 (`243.2ms`).
  - `GET /fapi/v1/depth?symbol=BTCUSDT&limit=5` → HTTP 200 (`238.3ms`).
  - `GET /futures/data/globalLongShortAccountRatio?symbol=BTCUSDT&period=1h&limit=3` → HTTP 200 (`231.5ms`, real exchange long/short positioning ratio!).
- **Suitability:** Public `fapi.binance.com` market-data endpoints are ideal for **Crypto Futures** (kept strictly separate from Spot prices/volume). Signed Account PDF endpoints remain disabled (`AUTH_REQUIRED`).

### 2.3 `Free Economic Calendar API — 54 Countries, JSON, No Key _ biquote.pdf`
- **Provider:** biquote (`https://biquote.io`), team behind brokerQ.
- **Authentication:** None (public JSON, keyless, CORS open).
- **Documented Endpoints:**
  - `GET /api/calendar` — filters: `from`, `to`, `countries` (comma-separated ISO codes), `importance` (`low` | `medium` | `high`), `type` (`event` | `indicator` | `holiday`). Default range: yesterday → +7 days.
  - `GET /api/calendar/upcoming` — next releases soonest first.
  - `GET /api/calendar/countries` — exact country list with currencies.
  - `GET /api/calendar/{eventId}/history` — past prints of one series (e.g. every NFP).
- **Critical Schema Semantics:**
  - `actual`, `forecast`, `previous` are `null` when unpublished (**never treat `null` as zero**).
  - `unit` + `multiplier` describe display scaling (e.g. `152000` with `multiplier="thousands"` — do not multiply out).
  - `timeMode != "exact"` means clock time is a placeholder — display date only and do not assume exact minute lockout without flagging.
  - `revisedPrevious` records prior-print revisions — compare `actual` against `forecast`, not `previous`.
  - Coverage: two non-overlapping feeds normalized together (MT5 calendar covering 22 majors + secondary feed for Turkey, CEE, Asian EM, Gulf). Rolling window ≈ 90 days back and 90 days forward.
- **Live Verification (`2026-12-20`):**
  - `GET /api/calendar/countries` → HTTP 200 (`268.1ms`, **`57` countries** — 3 more than the PDF headline "54 Countries").
  - `GET /api/calendar/upcoming` → HTTP 200 (`269.4ms`, `20` upcoming releases).
  - `GET /api/calendar?importance=high` → HTTP 200 (`276.7ms`, `11` high-impact releases).
- **Suitability:** Directly fills the empty `m10_economic_events` table (`0` rows previously!) with real keyless economic calendar data feeding M10 + M18 Rule `R09` blackout enforcement.

### 2.4 `Free Forex API for Python — Live Rates, No API Key _ biquote.pdf`
- **Provider:** biquote (`https://biquote.io`).
- **Authentication:** None. Rate limit: **`15,000` requests/min/IP** (fixed 1-minute window; `429` with `Retry-After: 60`, `X-RateLimit-*` headers).
- **Key Operational Rules from PDF:**
  - Use `mid` as FX/CFD price — **`last` and `volume` are ALWAYS `0`** on FX/CFD feeds (no central exchange tape).
  - Batch endpoint `GET /api/latest?symbols=EURUSD&symbols=XAUUSD` takes up to **100 symbols** using **repeated `symbols` query params** (comma-separated is NOT supported!).
  - `GET /api/{symbol}/ohlc?interval=1h&limit=500` — intervals: `1m`, `5m`, `15m`, `30m`, `1h`, `4h`, `1d`; up to `1,000` requested (see Reference PDF rolling window caps). **Bars arrive newest-first** (`sort_index()` required!).
  - Symbol discovery: `GET /api/symbols?quotedWithinDays=7` (~1,700 total catalogue; ~280 quoting live at any moment; live probe returned **695** quoted within 7 days!). Avoid `liveOnly=true` on weekends (returns nearly empty).
  - Closed markets return **HTTP 200** with last known price + `marketState: "closed"`, `stale`, `quoteAgeSeconds`. Never treat weekend closed FX quote as live. Optional `allowStale=false` returns HTTP `404` when quote age > 5 minutes.
  - Real-time streaming: SignalR WebSocket hub `https://biquote.io/hubs/tick` (`Subscribe`, `ReceiveTick`) — does not count against REST rate limit.
- **Note on Existing Code:** We should **not** install third-party `biquote` or `pysignalr` unnecessarily if raw `httpx` (already installed) cleanly covers REST + batching (and optionally evaluate WebSocket/SignalR protocol support cleanly).

### 2.5 `Free Market Data API Reference — Forex, Gold, Crypto, No Key _ biquote.pdf`
- **Provider:** biquote (`https://biquote.io`). Base URL `https://biquote.io`, REST prefix `/api`, health check `GET /health`.
- **Complete Endpoint Surface Documented:**
  - **Health:** `GET /health` (verified HTTP 200, `redis.connected: true`, `signalR.connectionCount: 732`).
  - **Ticks:** `GET /api/{symbol}`, `GET /api/latest` (repeated `symbols`), `GET /api/{symbol}/history`, `GET /api/active`.
  - **Symbols:** `GET /api/symbols`, `GET /api/symbols/search`, `GET /api/symbols/{name}` (`type`: `Forex`/`Stock`/`Crypto`/`Index`/`Commodity`, `source`: `MT5` or `MATRIKS`).
  - **Market Stats:** `GET /api/market/gainers`, `GET /api/market/losers`, `GET /api/market/most-active`, `GET /api/market/summary`.
  - **News:** `GET /api/news/market`, `GET /api/news/hn` (verified HTTP 200, 10 articles).
  - **Economic Calendar:** `/api/calendar`, `/upcoming`, `/countries`, `/{eventId}/history`.
  - **OHLC Rolling Window Caps (CRITICAL LIMITATION):** Not a deep historical archive! Rolling window caps:
    - `M1`: `300` bars | `M5`: `288` bars | `M15`: `192` bars | `M30`: `192` bars | `H1`: `168` bars (7 days) | `H4`: `180` bars (30 days) | `D1`: `500` bars.
    - Bars built from **mid price** (UTC open time). Forming bar carries `isOpen: true`. Filled outage bars carry `backfilled: true` (may be bid/last instead of mid). Forex `volume` is `0`; `tickVolume` holds tick count.
  - **SignalR Hub (`https://biquote.io/hubs/tick`):** Client→Server: `Subscribe`, `Unsubscribe`, `GetLatestTick`, `GetSubscriptions`. Server→Client: `ReceiveTick`, `ReceiveCandle`.
  - **Demo Trading Simulator (`/api/demo/*`):** Virtual USD accounts (`X-Demo-Key`, `20` new accounts/IP/day, 30-day inactivity deletion, **no slippage, commission, or swap**). **Decision:** Do **not** integrate biquote Demo Trading — this project already has a real connected MetaQuotes-Demo MT5 broker terminal (`5060453829`) and local M17 Paper Trading.
- **Error Handling:** `200`, `400`, `404` (unknown or >7d inactive, or `allowStale=false` >5m old), `429` (`error: "rate_limited"`, `Retry-After: 60`), `500`, `503` (store unreachable, retry after `Retry-After`).
- **Data Licensing / Terms:** Free public read endpoints, open CORS, attribution/fair-use respected.

### 2.6 `MetaTrader 5 Data as a REST API — Free MT5 Feed Over HTTP _ biquote.pdf`
- **Provider:** biquote (`https://biquote.io`).
- **Architectural Classification:** biquote is an **external read-only third-party MT5-over-HTTP + SignalR market-data wrapper** (its backend runs an MQL5 EA pushing ticks from brokers like `ScoreCM.com` / `Broker 1`).
  - It is **NOT** a wrapper around the user's own MetaQuotes-Demo terminal (`5060453829`).
  - It provides **NO** account history, positions, orders, or execution on the user's MT5 broker account.
  - Its sister commercial platform (`brokerQ`) is for running a brokerage, not consuming retail broker execution.
- **Integration Decision:** **Keep existing local MT5 IPC integration (`backend/app/market_data/mt5_service.py`) as the authoritative source for broker specs, execution quotes, account sync, and DEMO trading.** Use `biquote.io` strictly as a **secondary, clearly labeled read-only Forex/CFD reference, market-wide discovery, and economic calendar feed** (`source: biquote_market_data` / `biquote_calendar`), never merging biquote prices into MT5 execution prices!

---

## 3. Overlap, Complementarity & Integration Matrix

| Capability | Existing Local MT5 IPC | biquote.io (Docs #3–#6) | Binance Spot Public (Doc #1 + Live) | Binance USDⓈ-M Futures Public (Live; Doc #2 is Auth-Only) |
|---|---|---|---|---|
| **Auth Required** | Yes (local terminal `5060453829`) | **No** (read endpoints) | **No** (public market data) | **No** (market data) / **Yes** (Doc #2 account endpoints) |
| **Crypto Spot** | Limited broker CFDs | Crypto CFDs (`BTCUSD`, etc.) | **Primary** (`1,393` TRADING Spot pairs, real vol, L2, trades) | Separate derivatives market |
| **Crypto Futures** | None | None | None | **Primary** (`977` symbols, mark/index, funding, OI, L/S ratio, L2) |
| **Forex** | **Primary / Authoritative** (broker execution + tick vol) | **Secondary** (`695` active 7d symbols, cross-check, weekend last-quote status) | None | None |
| **Metals / Indices** | **Primary** (`XAUUSD`, etc.) | Secondary (`XAUUSD`, `US500`, etc.) | None | None (except tokenized/tradfi if listed) |
| **Economic Calendar** | Not exposed via Python MT5 IPC | **Primary** (`57` countries, actual/forecast/prev/revised, keyless) | None | None |
| **Real Exchange Volume** | No (FX tick volume only) | No (`volume=0` for FX/CFD; `tickVolume` only) | **Yes** (base + quote + trade count + taker buy vol) | **Yes** (contracts + quote + taker buy vol + OI) |
| **OHLC History Depth** | Deep (broker history) | Shallow rolling window (168–500 bars) | Deep (`limit` up to 1000/call, paginated) | Deep (`limit` up to 1500/call, paginated) |
| **Streaming** | Local IPC polling | SignalR `/hubs/tick` | WS `data-stream.binance.vision` | WS `fstream.binance.com` |
| **Rate Limits** | Local IPC | `15,000 req/min/IP` | `6,000 weight/min/IP` | `2,400 weight/min/IP` |
| **Broker Execution** | **MT5_DEMO Only** (`MT5_LIVE` disabled) | Simulator only (NOT used) | Disabled (no keys) | Disabled (no keys) |
| **Account History** | **Yes** (`27/27` deals synced) | Simulator only | Requires API key | Requires API key (Doc #2) |

---

## 4. Key Gaps Discovered vs. Current Codebase

1. `m10_economic_events` in `E:\AI tool for tr\data\sqlite\trading_system.db` currently has **`0` rows** and `EconomicCalendarEngine` says `NO_LIVE_PROVIDER_CONFIGURED` — integrating `biquote.io` `/api/calendar` immediately populates real scheduled events for 57 countries and activates M18 Rule `R09`!
2. `BinancePublicConnector` only lists 5 hardcoded `supported_instruments` and lacks `exchangeInfo` dynamic discovery, `ticker/24hr`, `trades`, and WebSocket streaming.
3. `BinanceFuturesConnector` only implements `probe_health` — it lacks `exchangeInfo` discovery, `premiumIndex`, `fundingRate`, `openInterest`, `klines`, `depth`, `ticker/24hr`, and `globalLongShortAccountRatio`.
4. No `BiquoteMarketDataConnector` exists in `data_intelligence/connectors.py` yet (for `/api/symbols?quotedWithinDays=7`, `/api/latest`, `/api/{symbol}/ohlc`, `/api/market/gainers|losers|most-active`, and `/api/calendar`).
5. M02 `MultiMarketScannerEngine` only scans MT5 broker symbols — it needs distinct multi-market scanner groups (`CRYPTO_SPOT`, `CRYPTO_FUTURES`, `FOREX_BIQUOTE`, `MT5_BROKER`) without ever conflating provider prices or forcing broker execution on non-MT5 symbols.
6. No dedicated **Crypto Market Intelligence** layer (Spot vs Futures basis/spread, funding extremes, OI, long/short ratio, volume spikes, divergence) or **Forex Market Intelligence** layer (currency strength index from live FX matrix, session detection, USD strength, calendar event exposure, spread regime) exists yet.
7. `data/sqlite/trading_system.db` (`62` tables) needs lightweight indexed persistence for multi-market snapshots/analysis/provider health/calendar without altering any historical trading rows.
8. MOTI (`backend/app/voice/intelligence.py`) needs live intent handlers for BTC/ETH/altcoin Spot+Futures analysis, top Crypto/Forex trends, USD strength, unusual volume, economic calendar events, stale markets, and disconnected providers.

---

## 5. Observed Discrepancies Between Docs & Live APIs (`2026-12-20`)

1. biquote Calendar PDF states **"54 Countries"**, while live `GET /api/calendar/countries` returned **`57` countries**.
2. biquote Forex PDF sample shows `marketState` / `stale` / `quoteAgeSeconds`; live Sunday `GET /api/EURUSD` returned keys `symbol, bid, ask, last, volume, timestamp, source, exchange, high, low` — adapters must derive `age_seconds` / `stale` / `market_state` safely from `timestamp` when those fields are absent!
3. Binance Spot & Futures PDFs provided in `docs/` are partial sections (General only for Spot; signed Account only for Futures). All public market-data calls used in our integration (`ticker/24hr`, `bookTicker`, `klines`, `depth`, `trades`, `premiumIndex`, `fundingRate`, `openInterest`, `globalLongShortAccountRatio`) were independently verified live HTTP 200 on `2026-12-20` and are explicitly tagged as **outside the uploaded PDF excerpts** where applicable.
