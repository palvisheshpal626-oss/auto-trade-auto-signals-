# Advanced Chart Blank Screen Root Cause Report

**Date:** 2026-12-20  
**Project:** `E:\AI tool for tr`  
**Affected Screen:** `Advanced Chart Intelligence & TA Workstation (M03 + M04)` (`/charts`, `frontend/src/app/charts/page.tsx`)  
**Symptom Reported:** `1INCHUSDT` (`M15`, `CANDLESTICK`) rendered `0` bars with `Source: MT5 Terminal (WS: live)`, `Bid: 0.05000`, `Ask: 0.05010`, and message: `No historical bars available for 1INCHUSDT (M15). Log in to MT5 to load live broker candles.`

---

## 1. Authoritative Registry Resolution for `1INCHUSDT`

Live query against `GET http://127.0.0.1:8000/api/v1/market/registry?search=1INCHUSDT&limit=10`:

| Instrument ID | Market Category | Provider | Original Symbol | Trading Status | Historical | Live | Execution Eligible |
|---|---|---|---|---|---|---|---|
| `biquote_market_data:biquote.io:1INCHUSDT` | `CRYPTO` | `biquote_market_data` | `1INCHUSDT` | `DATA_ONLY` | `True` | `True` | `False` |
| `binance_spot_public:Binance Spot:1INCHUSDT` | `CRYPTO_SPOT` | `binance_spot_public` | `1INCHUSDT` | `DATA_ONLY` | `True` | `True` | `False` |
| `binance_futures_public:Binance Futures:1INCHUSDT` | `CRYPTO_PERPETUAL` | `binance_futures_public` | `1INCHUSDT` | `DATA_ONLY` | `True` | `True` | `False` |

`1INCHUSDT` is **not** an MT5 broker symbol. It is registered across three external providers, with `binance_spot_public` as the primary exchange spot venue.

---

## 2. Exact Root Causes Confirmed in Code & Live Responses

1. **`/charts` fetched candles from `/api/v1/analysis/chart-data/{symbol}`, not `/api/v1/market/candles/{symbol}`:**
   - Before fix, `GET /api/v1/analysis/chart-data/1INCHUSDT?timeframe=M15&chart_type=CANDLESTICK&count=50` returned HTTP `200` with `{"chart_type": "CANDLESTICK", "is_transformed": false, "count": 0, "bars": []}`.
2. **`backend/app/api/analysis_routes.py` routed strictly to MT5 IPC:**
   - `_resolve_candles()` only called `services.chart_ta.get_candles(symbol, tf_key, count=count)` which called MT5 IPC (`fetch_candles`) without accepting `provider` or `market` and without external provider routing.
   - `smc_routes.py` and `order_flow_routes.py` had the same gap (calling `services.smc.analyze` and `services.order_flow.analyze` strictly on MT5 IPC).
3. **Split-brain tick vs candle routing created the misleading Bid/Ask + 0 bars state:**
   - `/charts` fetched ticks from `GET /api/v1/market/tick/1INCHUSDT`, which auto-resolved `binance_spot_public` (`bid=0.0499`, `ask=0.0501`, `data_state=LIVE`).
   - Meanwhile candles came from MT5-only `/api/v1/analysis/chart-data/1INCHUSDT` (`0` bars).
4. **Hardcoded MT5 labels & WS gating on the frontend:**
   - `frontend/src/components/charts/MT5TerminalChart.tsx:1461` hardcoded `Source: MT5 Terminal (WS: ...)`.
   - `frontend/src/app/charts/page.tsx:379` tied `wsStatus` to `statusData?.services.mt5?.status === "connected"` instead of the selected instrument's provider and tick freshness.
   - `frontend/src/app/charts/page.tsx:391` hardcoded `No historical bars available for {symbol} ({timeframe}). Log into MT5 to load live broker candles.`.
   - `frontend/src/app/charts/page.tsx:284` discarded the second `item` argument (`provider`, `market_category`, `original_symbol`) from `<GlobalMarketSelector>` and ignored URL query parameters (`?symbol=&provider=&market=&timeframe=`).
5. **Silent HTTP failure swallowing in external connectors:**
   - `BinancePublicConnector.fetch_candles`, `BinanceFuturesConnector.fetch_candles`, and `BiquoteMarketDataConnector.fetch_candles` returned `[]` on non-200 HTTP responses, allowing failed upstream calls to masquerade as empty HTTP `200` responses.
6. **Additional defects found during audit:**
   - `charts/page.tsx` read `sr.zones ?? []` instead of merging `sr.support` and `sr.resistance`.
   - `charts/page.tsx` read `fb.retracement_levels ?? {}` instead of `fb.fibonacci?.retracement_levels ?? {}`.
   - `charts/page.tsx` called `/api/v1/opportunities/signals?limit=100` (HTTP `404`); the active route is `/api/v1/opportunities/unified-signals?limit=100`.
   - `MT5TerminalChart.tsx` used `c.tick_volume ?? c.real_volume ?? 0` which displayed `Vol 0` on Binance Spot candles where `tick_volume=0` and `real_volume` holds exchange base volume.
   - `chart_ta/engine.py:341` hardcoded `"using MT5 tick_volume"` even for non-MT5 providers.
   - `ScannerSymbolRegistry` had no `total_discovered()` method, causing `M02` error when the catalog was empty in tests.
   - `multi_market.py`, `pattern_scanner.py`, and `signal_engine.py` called `executescript()` inside `sqlite.transaction()` (`cannot rollback - no transaction is active` warning).
   - `pattern_scanner.py` `_pat_id()` omitted `start_candle_utc`, causing consecutive-bar patterns to collide in `mm_detected_patterns` (SQLite rows previously dropped from 278 to 265).
   - Live WS handler on `/charts` initially flipped `XAUUSD` to `LIVE_UPDATING` on Sunday when a cached tick arrived without checking tick age `<= 90s`.
