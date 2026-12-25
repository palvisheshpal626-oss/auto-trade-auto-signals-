# Crypto Futures Data Engine Report

**Generated UTC:** `2026-12-22T20:35:00Z`  
**Evidence Snapshot:** `cf_final_evidence.json` (`2026-12-22T20:28:33.682750+00:00` → `2026-12-22T20:30:08.948100+00:00`), DuckDB snapshot (`2026-12-22T20:27:40Z`), `pytest` run (`task-11713`), and live WS diagnostic (`task-11646`).  
**Primary Market:** Binance USDⓈ-M USDT Perpetual Futures (`provider = binance_futures_public`, `contract_type = PERPETUAL`, `quote_asset = USDT`, `margin_asset = USDT`, `status = TRADING`).  
**Official Docs Reference:** `https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures`

## 1. Architecture & Components Reused

- New engine package: `backend/app/crypto_futures/data_engine.py` (`BinanceFuturesDataEngine`, `BinanceFuturesWSManager`, `RateLimitGuard`).
- Reuses existing `app.data_intelligence.connectors.BinanceFuturesConnector` conventions (`USER_AGENT`) and `app.persistence.duckdb_store.DuckDBStore`.
- Strictly isolated from Binance Spot, COIN-M Futures, TradFi perpetuals (`TRADIFI_PERPETUAL`), settling/delivery contracts, USDC/USD1/BTC-margined contracts, Forex, and MT5.
- Closed-candle enforcement defaults to `exclude_unclosed=True` so live unfinished bars cannot leak into indicators, patterns, strategies, or outcome evaluation.

## 2. Dynamic Futures Universe & Strict Filtering

Live `GET https://fapi.binance.com/fapi/v1/exchangeInfo` refresh at `2026-12-22T20:28:38.619626+00:00` (`4,591 ms`):

| Metric | Count / Value |
|---|---|
| Eligible USDⓈ-M USDT Perpetuals (`PERPETUAL`, `USDT`, `TRADING`) | **517** |
| Tier 1 (High Liquidity) | **15** |
| Tier 2 (Medium Liquidity) | **40** |
| Tier 3 (Remaining Eligible) | **462** |
| Top 10 Dynamic Symbols (by `liquidity_score`) | `BTCUSDT`, `ETHUSDT`, `BTWUSDT`, `XRPUSDT`, `SOLUSDT`, `ZECUSDT`, `HYPEUSDT`, `SKYAIUSDT`, `BNBUSDT`, `DOGEUSDT` |

**Excluded Contracts Summary (Live `exchangeInfo`):**
- `TRADIFI_PERPETUAL:USDT:TRADING`: `259` (previously mixed into M02's `832` count; now excluded)
- `PERPETUAL:USDT:SETTLING`: `141`
- `PERPETUAL:USDC:TRADING`: `39`
- `TRADIFI_PERPETUAL:USDC:PENDING_TRADING`: `6`
- `TRADIFI_PERPETUAL:USDC:TRADING`: `7`
- `PERPETUAL:USDC:SETTLING`: `2`, `PERPETUAL:USD1:TRADING`: `2`, `PERPETUAL:U:TRADING`: `2`
- `CURRENT_QUARTER:USDT:TRADING`: `2`, `NEXT_QUARTER:USDT:TRADING`: `2`
- `PERPETUAL:BTC:TRADING`: `1`, `PERPETUAL:USDT:PENDING_TRADING`: `1`, `TRADIFI_PERPETUAL:USDT:SETTLING`: `1`, `TRADIFI_PERPETUAL:USD1:TRADING`: `1`

**Verification of the 10 Target Contracts (Dynamically Ranked, Not Hardcoded):**

| Symbol | Tier | Liquidity Score | 24h Quote Vol | Spread (bps) | 24h Trades | Tick Size | Step Size | Min Notional (USDT) |
|---|---|---|---|---|---|---|---|---|
| `BTCUSDT` | `TIER_1` | `99.98` | `\$10,604.9M` | `0.021` | `5,335,579` | `0.1` | `0.001` | `50.0` |
| `ETHUSDT` | `TIER_1` | `99.93` | `\$7,227.6M` | `0.066` | `6,468,694` | `0.01` | `0.001` | `20.0` |
| `XRPUSDT` | `TIER_1` | `98.69` | `\$402.4M` | `1.311` | `1,076,376` | `0.0001` | `0.1` | `5.0` |
| `SOLUSDT` | `TIER_1` | `98.31` | `\$1,002.5M` | `1.692` | `1,465,814` | `0.01` | `0.01` | `5.0` |
| `DOGEUSDT` | `TIER_1` | `97.16` | `\$235.5M` | `2.013` | `713,953` | `0.00001` | `1.0` | `5.0` |
| `BNBUSDT` | `TIER_1` | `95.19` | `\$176.4M` | `0.221` | `798,013` | `0.01` | `0.01` | `5.0` |
| `LINKUSDT` | `TIER_2` | `83.75` | `\$79.3M` | `1.296` | `386,693` | `0.001` | `0.01` | `20.0` |
| `AVAXUSDT` | `TIER_2` | `77.11` | `\$46.2M` | `1.757` | `298,959` | `0.001` | `1.0` | `5.0` |
| `ADAUSDT` | `TIER_2` | `75.83` | `\$84.9M` | `7.933` | `281,390` | `0.0001` | `1.0` | `5.0` |
| `1INCHUSDT` | `TIER_3` | `42.86` | `\$1.5M` | `12.168` | `40,659` | `0.00001` | `1.0` | `5.0` |

## 3. Dual WebSocket Architecture & Empirical Root-Cause Fix

Binance USDⓈ-M Futures splits real-time streams across two distinct endpoints (empirically confirmed during probes):
- **`wss://fstream.binance.com/public/stream`**: order book depth (`@depth20@500ms`)
- **`wss://fstream.binance.com/market/stream`**: market and derivatives feeds (`!markPrice@arr@1s`, `!forceOrder@arr`, `@aggTrade`)

### Defects Diagnosed & Resolved
1. **Legacy combined `/stream` endpoint**: delivered `0` messages for `markPrice` and `aggTrade` and dropped every ~4.5s (`mark_prices_cached=0`). Resolved by refactoring `BinanceFuturesWSManager` to dual `/public/stream` + `/market/stream` sockets with list-payload decoding (`mark_prices_cached` rose from `0` to `1,015`).
2. **`@bookTicker` event-loop saturation**: Subscribing to 12 `@bookTicker` streams alongside 12 `@depth20@500ms` streams generated `7,181` parsed payloads in 5s (`18,372` in 20s) and caused `3` reconnects in 20s (`19` reconnects observed in ~2 min during browser verification) plus `1.8–2.6s` API response latency. Isolated benchmark (`task-11646`, ~22s):
   - `pub_book+depth20_12`: `3,084` msgs (`136/s`)
   - `pub_depth20_500ms_12`: `189` msgs (`9/s`, `drops=0`)
   - `mkt_mark+agg_12`: `196` msgs (`9/s`, `drops=0`)
   **Fix:** Removed `@bookTicker` from `build_stream_urls()` and derived live best bid/ask from `@depth20@500ms` top-of-book (`source="WS_DEPTH20_TOB"`). The `@bookTicker` parser remains intact for explicit streams and unit tests.

### Post-Fix 30-Second Dual-WS Stability Test (`task-11678`)

| t (s) | API Latency (ms) | Effective State | `public_ok` | `market_ok` | Items Processed (`msgs`*) | Dedup Dropped | Reconnects | `book_cached` | `mark_cached` | `ob_cached` | `liqs` | `last_error` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 5 | `1528.0` | `WS_LIVE` | `True` | `True` | `565` | `0` | `0` | `12` | `0` | `12` | `0` | `null` |
| 10 | `1440.5` | `WS_LIVE` | `True` | `True` | `2428` | `0` | `0` | `12` | `1015` | `12` | `2` | `null` |
| 15 | `4.5` | `WS_LIVE` | `True` | `True` | `2559` | `0` | `1` | `12` | `1015` | `12` | `3` | `null` |
| 20 | `543.1` | `WS_LIVE` | `True` | `True` | `3959` | `0` | `1` | `12` | `1015` | `12` | `4` | `null` |
| 25 | `1023.6` | `WS_LIVE` | `True` | `True` | `7161` | `0` | `1` | `12` | `1015` | `12` | `8` | `null` |
| 30 | `24.3` | `WS_LIVE` | `True` | `True` | `8616` | `0` | `1` | `12` | `1015` | `12` | `8` | `null` |

*`msgs` increments once per symbol object inside `!markPrice@arr@1s` (~1,015 symbols/s), not once per raw WebSocket frame. Periodic 0.5–1.5s API latency spikes still occur when background M02/MT5/CryptoFutures tasks share the FastAPI event loop. One transient reconnect occurred between `t=10s` and `t=15s` and recovered automatically with `last_error=null` and `last_ping_pong_ok=True` (`seconds_since_last_message=0.15s`, `is_stale=False`, `streams_count=26`).*

## 4. Rate-Limit Guard, REST Fallback & Provenance

- `RateLimitGuard` tracks `x-mbx-used-weight-1m` (soft cap `1800`, hard limit `2400`) with exponential backoff on HTTP `418/429/5xx`.
- Post-restart telemetry (`2026-12-22T20:29:13Z`): `rest_requests_total=66`, `rest_failures_total=0`, `used_weight_1m=58 / 2400`, `rate_limit_hits=0`, `outage_active=False`.
- Earlier session telemetry (`task-11646`, PID `8952`): `rest_requests_total=250`, `rest_failures_total=0`, `used_weight_1m=34 / 2400`.
- Symbols outside the 12-symbol WS cap (`LINKUSDT`, `AVAXUSDT`, `ADAUSDT`, `1INCHUSDT`) automatically fall back to live REST (`transport = REST_FALLBACK`, `data_state = LIVE`).
- Public REST liquidation endpoints are unavailable without auth (`/fapi/v1/forceOrders` -> HTTP `401`, `/fapi/v1/allForceOrders` -> HTTP `404`), so liquidation data comes strictly from live WS `!forceOrder@arr`.

## 5. DuckDB Time-Series Persistence

Measured directly from `E:\AI tool for tr\data\duckdb\research.duckdb` at `2026-12-22T20:27:40Z` (read-only snapshot while port `8000` was stopped between restarts):

| Table | Rows | Coverage |
|---|---|---|
| `cf_candles` | **`18,436`** | 16 USDⓈ-M USDT Perpetuals (`BTCUSDT`: `2,412` bars / `8` TFs; `ETHUSDT`: `2,412` bars / `8` TFs; `BNBUSDT/SOLUSDT/XRPUSDT`: `1,601` / `4` TFs; 11 other pairs: `800–801` / `4` TFs) |
| `cf_oi_history` | **`494`** | Historical Open Interest snapshots |
| `cf_funding_history` | **`640`** | Historical 8h funding rates |
| `cf_liquidations` | **`65`** | Live WS `!forceOrder@arr` events (e.g., `BTCUSDT BUY \$27,706.20` at `2026-12-22T20:27:34.063Z`) |

## 6. Known Limitations

- WS cap is `12` concurrent depth/aggTrade symbols out of `517` eligible contracts; remaining symbols use REST fallback on scan/inspection.
- `1` transient WS reconnect occurred during the 30s post-fix test (recovered cleanly with `last_error=null`); full multi-hour soak stability is not yet measured.
- Event-loop sharing with M02/MT5/markPrice-array parsing still causes intermittent `0.5–1.5s` API latency spikes.
- `cf_candles` DuckDB file holds an exclusive Windows lock while FastAPI runs, so external offline reads require stopping the backend or querying through FastAPI APIs.

## 7. Final Verdict

- **IMPLEMENTED:** Dynamic 517-contract `exchangeInfo` universe with Tier 1/2/3 ranking, strict contract filtering, dual `/public/stream` + `/market/stream` WS manager with `WS_DEPTH20_TOB`, REST fallback, `RateLimitGuard`, closed-candle filter, and DuckDB time-series storage.
- **VERIFIED:** Live `exchangeInfo` filtering (`517` eligible, `259` TradFi excluded), 10/10 target contracts dynamically ranked, 30s post-fix dual-WS recovery (`mark_cached=1015`, `ob_cached=12`, `book_cached=12`, `liqs=8`, `0` dedup anomalies), `rest_failures_total=0` across `66` and `250` requests, DuckDB persistence (`18,436` candles, `494` OI, `640` funding, `65` liquidations), unit tests `test_ws_dedup_and_liquidation_buffer` & `test_rate_limit_guard_backoff` (`pytest`: `22 passed`).
- **PARTIALLY VERIFIED:** Long-duration multi-hour WS soak stability (30s verified with 1 transient self-recovered reconnect); full-517 simultaneous WS streaming (capped at `12` WS + REST fallback for others).
- **FAILED:** None on data retrieval after dual-WS and `@bookTicker` fixes (initial combined `/stream` failed markPrice/aggTrade and was replaced).
- **NOT TESTED:** Authenticated Binance Demo/Testnet private user-data WS (`listenKey`), forced 429/418 upstream outage simulation in production.
- **NOT READY FOR LIVE:** Public data engine alone does not authorize live trading; overall terminal verdict remains `NOT_READY_FOR_LIVE`.
