# Crypto Live M02 Scanner Execution Audit

**Project:** `E:\AI tool for tr`  
**Audit Date (UTC):** `2026-12-20` (`14:35Z` – `15:17Z`, Sunday — Crypto markets open 24/7; Forex/MT5 metals closed for weekend)  
**Mode:** Strictly read-only diagnostic and live verification. No strategy thresholds changed. No orders executed. `AUTO: STOPPED`, `MODE: DEMO`, `MT5_LIVE` disabled.  
**Report Path:** `E:\AI tool for tr\docs\CRYPTO_LIVE_M02_SCANNER_EXECUTION_AUDIT.md`

---

## Executive Verdict

**FINAL ACCEPTANCE VERDICT: `FAIL` (M02 Crypto-Only Analysis Pipeline)**

Under the stated acceptance criterion — *"The test passes only if the actual M02 worker completes Crypto market analysis and its persisted results match the dashboard"* — the existing **M02 `MultiMarketScannerEngine`** (`backend/app/scanner/engine.py`) **fails** because it is architecturally wired exclusively to **MT5 Broker IPC symbols** (`provider="mt5_broker_terminal"`, `market="MT5_BROKER"`) and performs **zero** Crypto discovery, **zero** Binance tick/candle retrieval, **zero** technical indicator calculation, **zero** multi-timeframe analysis, **zero** pattern detection, **zero** strategy evaluation, and **zero** signal generation (`analysis_completed_count = 0` hardcoded at `engine.py:346`).

Separate non-M02 modules **do** successfully pull live, strictly separated Binance Spot (`binance_spot_public`) and Binance USD-M Futures (`binance_futures_public`) market data, compute indicators/MTF/patterns, and render live charts on `/charts`. However, this audit also uncovered **six concrete operational defects** across M02, `MultiMarketIntelligenceEngine`, `MultiMarketPatternScanner`, and `/scanner`.

### Safety Verification

| Check | Baseline | Post-Test | Status |
|---|---|---|---|
| Autonomous mode | `AUTO: STOPPED` | `AUTO: STOPPED` | PASS |
| Account mode | `MT5_DEMO` (`96033.43 USD`) | `MT5_DEMO` (`96033.43 USD`) | PASS |
| `MT5_LIVE` execution | Disabled | Disabled | PASS |
| `mt5_synced_deals` count | `27` | `27` | PASS (0 orders placed) |
| `m19_trades` count | `16` | `16` | PASS (0 orders placed) |
| Strategy thresholds | Unchanged | Unchanged | PASS |
| Prior `mm_scan_cycles` rows | `75` (at server startup `14:36Z`) | `93` (appended only; 0 deleted) | PASS |

---

## 1. Authoritative Registry Verification (10 Test Symbols)

Source: `GET http://127.0.0.1:8000/api/v1/market/registry?search={symbol}&limit=100`

All **10/10** representative symbols are registered and active as `DATA_ONLY` market-data instruments on **both** `binance_spot_public` and `binance_futures_public` separately (plus `biquote_market_data`, excluded from this test). All support `M1, M5, M15, M30, H1, H4, D1, W1`, with `historical_available=true`, `live_available=true`, `execution_available=false`.

| Symbol | Binance Spot Instrument ID | Spot Market | Binance Futures Instrument ID | Futures Market | Status |
|---|---|---|---|---|---|
| `BTCUSDT` | `binance_spot_public:Binance Spot:BTCUSDT` | `CRYPTO_SPOT` | `binance_futures_public:Binance Futures:BTCUSDT` | `CRYPTO_PERPETUAL` | `DATA_ONLY` |
| `ETHUSDT` | `binance_spot_public:Binance Spot:ETHUSDT` | `CRYPTO_SPOT` | `binance_futures_public:Binance Futures:ETHUSDT` | `CRYPTO_PERPETUAL` | `DATA_ONLY` |
| `BNBUSDT` | `binance_spot_public:Binance Spot:BNBUSDT` | `CRYPTO_SPOT` | `binance_futures_public:Binance Futures:BNBUSDT` | `CRYPTO_PERPETUAL` | `DATA_ONLY` |
| `SOLUSDT` | `binance_spot_public:Binance Spot:SOLUSDT` | `CRYPTO_SPOT` | `binance_futures_public:Binance Futures:SOLUSDT` | `CRYPTO_PERPETUAL` | `DATA_ONLY` |
| `XRPUSDT` | `binance_spot_public:Binance Spot:XRPUSDT` | `CRYPTO_SPOT` | `binance_futures_public:Binance Futures:XRPUSDT` | `CRYPTO_PERPETUAL` | `DATA_ONLY` |
| `DOGEUSDT` | `binance_spot_public:Binance Spot:DOGEUSDT` | `CRYPTO_SPOT` | `binance_futures_public:Binance Futures:DOGEUSDT` | `CRYPTO_PERPETUAL` | `DATA_ONLY` |
| `ADAUSDT` | `binance_spot_public:Binance Spot:ADAUSDT` | `CRYPTO_SPOT` | `binance_futures_public:Binance Futures:ADAUSDT` | `CRYPTO_PERPETUAL` | `DATA_ONLY` |
| `1INCHUSDT` | `binance_spot_public:Binance Spot:1INCHUSDT` | `CRYPTO_SPOT` | `binance_futures_public:Binance Futures:1INCHUSDT` | `CRYPTO_PERPETUAL` | `DATA_ONLY` |
| `LINKUSDT` | `binance_spot_public:Binance Spot:LINKUSDT` | `CRYPTO_SPOT` | `binance_futures_public:Binance Futures:LINKUSDT` | `CRYPTO_PERPETUAL` | `DATA_ONLY` |
| `AVAXUSDT` | `binance_spot_public:Binance Spot:AVAXUSDT` | `CRYPTO_SPOT` | `binance_futures_public:Binance Futures:AVAXUSDT` | `CRYPTO_PERPETUAL` | `DATA_ONLY` |

---

## 2. Live Data Retrieval (Separate Spot vs Futures Runs)

### Run 1 (`14:38Z` – `14:40Z`): Transient Windows DNS Outage Observed

During Run 1, Windows DNS resolution intermittently failed with `[Errno 11001] getaddrinfo failed` (and one empty-message timeout on `ETHUSDT M5`). Because connectors set `raise_on_error=True`, the API **truthfully returned HTTP `502 PROVIDER_DISCONNECTED`** instead of serving cached/stale bars as live:

- `binance_spot_public`: Ticks `2/10` OK (`8` HTTP `502`), Candles `8/70` OK (`62` HTTP `502`).
- `binance_futures_public`: Ticks `7/10` OK (`3` HTTP `502`), Candles `54/70` OK (`16` HTTP `502`).

*(Note: Run 1 script also read `bid`/`ask` at top level instead of nested `tick.*`; corrected in Run 2.)*

### Run 2 (`14:41Z` – `14:46Z`): Live Ticks

Endpoints: `GET /api/v1/market/tick/{symbol}?provider={provider}&market={market}`

#### Binance Spot (`binance_spot_public`, `CRYPTO_SPOT`) — **10/10 OK**

| Symbol | HTTP | Bid | Ask | Mid | Spread | Broker Timestamp (UTC) | Age (s) | State | Transport | WS |
|---|---:|---:|---:|---:|---:|---|---:|---|---|---|
| `BTCUSDT` | 200 | 46262.36 | 46262.37 | 46262.365 | 0.01 | `2026-12-20T14:41:11.098668+00:00` | 0.0 | `LIVE_UPDATING` | `WS_AND_REST` | `true` |
| `ETHUSDT` | 200 | 1529.24 | 1529.25 | 1529.245 | 0.01 | `2026-12-20T14:41:31.482384+00:00` | 0.0 | `LIVE_UPDATING` | `WS_AND_REST` | `true` |
| `BNBUSDT` | 200 | 448.6 | 448.7 | 448.65 | 0.1 | `2026-12-20T14:41:47.944986+00:00` | 0.0 | `LIVE_UPDATING` | `WS_AND_REST` | `true` |
| `SOLUSDT` | 200 | 60.02 | 60.03 | 60.025 | 0.01 | `2026-12-20T14:42:06.452529+00:00` | 0.0 | `LIVE_UPDATING` | `WS_AND_REST` | `true` |
| `XRPUSDT` | 200 | 0.7811 | 0.7812 | 0.78115 | 0.0001 | `2026-12-20T14:42:23.089978+00:00` | 0.0 | `LIVE_UPDATING` | `WS_AND_REST` | `true` |
| `DOGEUSDT` | 200 | 0.04961 | 0.04962 | 0.049615 | 0.00001 | `2026-12-20T14:42:49.134808+00:00` | 0.0 | `LIVE_UPDATING` | `WS_AND_REST` | `true` |
| `ADAUSDT` | 200 | 0.1321 | 0.1322 | 0.13215 | 0.0001 | `2026-12-20T14:43:13.088872+00:00` | 0.0 | `LIVE_UPDATING` | `WS_AND_REST` | `true` |
| `1INCHUSDT` | 200 | 0.05 | 0.0502 | 0.0501 | 0.0002 | `2026-12-20T14:43:32.913986+00:00` | 0.0 | `LIVE_UPDATING` | `WS_AND_REST` | `true` |
| `LINKUSDT` | 200 | 7.894 | 7.895 | 7.8945 | 0.001 | `2026-12-20T14:43:49.497446+00:00` | 0.0 | `LIVE_UPDATING` | `WS_AND_REST` | `true` |
| `AVAXUSDT` | 200 | 5.995 | 5.996 | 5.9955 | 0.001 | `2026-12-20T14:44:11.453183+00:00` | 0.0 | `LIVE_UPDATING` | `WS_AND_REST` | `true` |

#### Binance Futures (`binance_futures_public`, `CRYPTO_FUTURES`) — **10/10 OK**

| Symbol | HTTP | Bid | Ask | Mid | Spread | Broker Timestamp (UTC) | Age (s) | State | Transport | WS |
|---|---:|---:|---:|---:|---:|---|---:|---|---|---|
| `BTCUSDT` | 200 | 46272.1 | 46272.2 | 46272.15 | 0.1 | `2026-12-20T14:44:24.613000+00:00` | 0.0 | `LIVE_UPDATING` | `REST_FALLBACK` | `false` |
| `ETHUSDT` | 200 | 1529.69 | 1529.7 | 1529.695 | 0.01 | `2026-12-20T14:44:40.673000+00:00` | 0.0 | `LIVE_UPDATING` | `REST_FALLBACK` | `false` |
| `BNBUSDT` | 200 | 448.89 | 448.9 | 448.895 | 0.01 | `2026-12-20T14:44:48.502000+00:00` | 0.0 | `LIVE_UPDATING` | `REST_FALLBACK` | `false` |
| `SOLUSDT` | 200 | 60.09 | 60.1 | 60.095 | 0.01 | `2026-12-20T14:45:01.476000+00:00` | 0.0 | `LIVE_UPDATING` | `REST_FALLBACK` | `false` |
| `XRPUSDT` | 200 | 0.7807 | 0.7808 | 0.78075 | 0.0001 | `2026-12-20T14:45:11.967000+00:00` | 0.0 | `LIVE_UPDATING` | `REST_FALLBACK` | `false` |
| `DOGEUSDT` | 200 | 0.04963 | 0.04964 | 0.049635 | 0.00001 | `2026-12-20T14:45:20.678000+00:00` | 0.0 | `LIVE_UPDATING` | `REST_FALLBACK` | `false` |
| `ADAUSDT` | 200 | 0.1322 | 0.1323 | 0.13225 | 0.0001 | `2026-12-20T14:45:27.185000+00:00` | 0.0 | `LIVE_UPDATING` | `REST_FALLBACK` | `false` |
| `1INCHUSDT` | 200 | 0.04997 | 0.04998 | 0.049975 | 0.00001 | `2026-12-20T14:45:35.997000+00:00` | 0.1 | `LIVE_UPDATING` | `REST_FALLBACK` | `false` |
| `LINKUSDT` | 200 | 7.902 | 7.903 | 7.9025 | 0.001 | `2026-12-20T14:45:44.525000+00:00` | 0.0 | `LIVE_UPDATING` | `REST_FALLBACK` | `false` |
| `AVAXUSDT` | 200 | 6.0 | 6.001 | 6.0005 | 0.001 | `2026-12-20T14:45:57.629000+00:00` | 0.0 | `LIVE_UPDATING` | `REST_FALLBACK` | `false` |

### Run 2: Historical OHLCV Candles (7 Timeframes: `M1, M5, M15, M30, H1, H4, D1`)

Endpoint: `GET /api/v1/market/candles/{symbol}?provider={provider}&market={market}&timeframe={tf}&count=100`

#### Binance Spot (`binance_spot_public`, `volume_type=EXCHANGE_BASE`) — **70/70 OK**

| Symbol | M1 | M5 | M15 | M30 | H1 | H4 | D1 | Latest M15 UTC | M15 Close | M15 Real Vol | M15 Age (s) |
|---|---|---|---|---|---|---|---|---|---:|---:|---:|
| `BTCUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 46276.04 | 249 | 675.5 |
| `ETHUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 1529.25 | 7315 | 696.2 |
| `BNBUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 448.4 | 1753 | 711.8 |
| `SOLUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 60.04 | 45180 | 731.0 |
| `XRPUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 0.7808 | 929601 | 749.7 |
| `DOGEUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 0.04961 | 8837555 | 777.3 |
| `ADAUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 0.1322 | 3950926 | 796.8 |
| `1INCHUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 0.05 | 26159 | 818.0 |
| `LINKUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 7.895 | 15816 | 837.5 |
| `AVAXUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 5.996 | 10764 | 854.9 |

#### Binance Futures (`binance_futures_public`, `volume_type=EXCHANGE_FUTURES_CONTRACTS`) — **65/70 OK**

| Symbol | M1 | M5 | M15 | M30 | H1 | H4 | D1 | Latest M15 UTC | M15 Close | M15 Real Vol | M15 Age (s) |
|---|---|---|---|---|---|---|---|---|---:|---:|---:|
| `BTCUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 46244.3 | 5066 | 870.7 |
| `ETHUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 1529.35 | 154614 | 883.4 |
| `BNBUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:30:00Z` | 448.84 | 9610 | 891.5 |
| `SOLUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:45:00Z` | 60.1 | 1715 | 5.5 |
| `XRPUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:45:00Z` | 0.7807 | 110363 | 14.0 |
| `DOGEUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:45:00Z` | 0.04963 | 2067832 | 23.1 |
| `ADAUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:45:00Z` | 0.1322 | 125171 | 30.0 |
| `1INCHUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:45:00Z` | 0.04997 | 4122 | 39.9 |
| `LINKUSDT` | 100 | 100 | 100 | 100 | 100 | 100 | 100 | `2026-12-20T14:45:00Z` | 7.905 | 16662 | 47.2 |
| `AVAXUSDT` | 100 | 100 | **502** | **502** | **502** | **502** | **502** | `None` | — | — | — |

Exact `AVAXUSDT` Futures errors:
- `M15`: `HTTP 502 PROVIDER_DISCONNECTED` (`binance_futures_public candle fetch failed for AVAXUSDT (M15): ` — timeout)
- `M30, H1, H4, D1`: `HTTP 502 PROVIDER_DISCONNECTED` (`[Errno 11001] getaddrinfo failed`)

Sample candle quality checks (`BTCUSDT M15`, `1INCHUSDT H1`): `gaps=0`, `rejected_count=0`, `data_state="HISTORICAL_DATA_READY"`, `tick_volume=0`, non-zero `real_volume` (`EXCHANGE_BASE` on Spot vs `EXCHANGE_FUTURES_CONTRACTS` on Futures — strictly distinct).

---

## 3. Real M02 Pipeline Audit (12-Stage Verdict + 3 Consecutive Cycles)

### Three Consecutive Real M02 Cycles (`POST /api/v1/scanner/scan`)

| Run | Scan ID | Batch | UTC Timestamp | Discovered | Selected | Scanned | Tick OK | Tick Fail | Hist CP | TA Done | Tradable | Closed | Duration (ms) | `category=CRYPTO` | `search=USDT` |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `m02-d8085443` | 93 | `2026-12-20T14:40:43.271485Z` | 13,087 | 350 | 350 | **0** | **350** | 32 | **0** | 0 | 58 | 1,694.65 | **0** | **0** |
| 2 | `m02-69ca56c2` | 95 | `2026-12-20T14:40:46.440838Z` | 13,087 | 350 | 350 | **0** | **350** | 32 | **0** | 0 | 77 | 1,769.44 | **0** | **0** |
| 3 | `m02-af227791` | 97 | `2026-12-20T14:40:49.722752Z` | 13,087 | 350 | 350 | **0** | **350** | 32 | **0** | 0 | 348 | 1,535.76 | **0** | **0** |

*(Note: M02's background scheduler ticks every `2.0s` (`scan_interval_sec=2.0`), advancing batch numbers between manual POST calls. At `15:04:59Z`, M02 had reached `batch=501`, `scan_id=m02-20cc63ed`, still with `analysis_completed_count=0`.)*

Top failure reasons recorded by M02:
- Run 1: `No tick data available from M01.: 290`, `Missing or stale broker tick timestamp.: 58`, `Abnormal spread ratio: 85.5385 > 0.05: 1`, `Stale tick: age 4600869.76s > 10.0s.: 1`, `Abnormal spread ratio: 8899.9231 > 0.05: 1`, `Stale tick: age 4593291.71s > 10.0s.: 1`.
- Run 2: `No tick data available from M01.: 271`, `Missing or stale broker tick timestamp.: 58`, `Market session closed (BROKER_RESTRICTED).: 19`.
- Run 3: `Market session closed (BROKER_RESTRICTED).: 290`, `Missing or stale broker tick timestamp.: 58`.

Signal endpoint check: `POST /api/v1/scanner/scan-all-signals?timeframe=M15&max_symbols=250` returned:
`{"scanned_count": 250, "signals_count": 0, "buy_count": 0, "sell_count": 0, "wait_count": 0, "signals": []}`.

### M02 12-Stage Verification Matrix (Crypto-Only)

| # | Stage | M02 Actual Result | Exact Root Cause / File:Line |
|---|---|---|---|
| 1 | Instrument discovered | **FAIL** (0 Binance Spot/Futures) | `scanner/registry.py:48-50` calls `M01 SymbolDiscoveryService.discover_all()` — MT5 IPC only (`13,087` symbols). |
| 2 | Instrument selected | **FAIL** (no Crypto-only mode) | `scanner/engine.py:179-210` rotates 350 MT5 symbols (`pinned + 60 visible FOREX + rotating slice`). No category/provider filter on `run_scan_cycle()` or `POST /api/v1/scanner/scan`. |
| 3 | Provider resolved | **FAIL** (hardcoded MT5) | `scanner/engine.py:298-299` hardcodes `provider="mt5_broker_terminal"` and `market="MT5_BROKER"` on every `ScannerSnapshot`. |
| 4 | Historical candles retrieved | **FAIL** (never fetches candles) | `scanner/engine.py:262-267` only reads `sqlite.get_checkpoint(s.broker_symbol, "M15")` (`m01_ingestion_checkpoints`). `USDT` checkpoints in SQLite: **`0`**. |
| 5 | Live tick retrieved | **FAIL** (0 Binance ticks) | `scanner/engine.py:234-236` only reads `market_data.ticks.get_latest_tick(s.broker_symbol, auto_select=False)` (M01 MT5 in-memory cache). |
| 6 | Data freshness validated | **NOT REACHED FOR CRYPTO** | Validated MT5 weekend/non-subscribed symbols only (`0` valid, `350` failed). |
| 7 | Technical indicators calculated | **FAIL** (not implemented in M02) | Zero indicator calls inside `run_scan_cycle()`. |
| 8 | Multi-timeframe analysis completed | **FAIL** (not implemented in M02) | Zero MTF calls; `available_timeframes = 1 if cp else 0` (`engine.py:293`). |
| 9 | Candlestick & chart patterns detected | **FAIL** (not implemented in M02) | Separate `MultiMarketPatternScanner` (`chart_ta/pattern_scanner.py`) only scans 11 hardcoded mixed Spot/Futures/Forex/MT5 targets. |
| 10 | Strategy evaluation completed | **FAIL** (not implemented in M02) | `self.metrics.analysis_completed_count = 0` hardcoded at `engine.py:346`. |
| 11 | Signals generated or rejected | **FAIL** (0 signals) | `scanner_routes.py:235-259` `scan-all-signals` iterates MT5 `query_snapshots()`, skips `not snap.is_tradable`, and does not pass `provider`/`market` to `chart_ta.get_candles()`. |
| 12 | Opportunities ranked & persisted | **FAIL** (in-memory only) | M02 only persists cursor `(universe_cursor, batch_number)` in `m02_scanner_state`; `_scan_history` (`engine.py:351-371`) is **in-memory only** and lost on restart. |

### Root-Cause Classification of Previous Failure (`350 selected / 0 ticks / 30 checkpoints / 0 TA-analyzed`)

| Subsystem | Verdict | Evidence |
|---|---|---|
| Provider routing | **DEFECT** | M02 never routes to `binance_spot_public` or `binance_futures_public`; hardcoded `mt5_broker_terminal`. |
| Symbol mapping | **DEFECT** | `ScannerSymbolRegistry` holds MT5 broker symbols only; `0` Binance symbols mapped. |
| Market category filtering | **DEFECT** | No Crypto-only parameter on `POST /api/v1/scanner/scan` or `POST /api/v1/data-intelligence/multi-market/refresh`. |
| Tick subscription | **DEFECT** | M02 polls M01 MT5 memory with `auto_select=False` (`289–290` missing ticks + `58` stale weekend timestamps). |
| Candle retrieval | **DEFECT** | M02 checks SQLite `m01_ingestion_checkpoints` (`30–42` hits on MT5 ETFs/FX only — e.g. `BTCL`, `BTCZ`, `BTCO` are MT5 ETF tickers, **0** `USDT` rows). |
| Scanner worker | **GAP** | Running smoothly every `2s` (`batch=501`), but executes MT5 tick check only. |
| Analysis pipeline | **DEFECT** | Hardcodes `analysis_completed_count = 0` (`engine.py:346`). |
| Persistence | **DEFECT** | `m02_scanner_state` stores cursor/batch only; per-cycle history is volatile in memory. |
| Dashboard counters | **DEFECT** | `/api/v1/scanner/audit-summary` `multi_market_groups` shows `MT5_BROKER` `failed: 0` even when `m02_mt5_scanner.data_failed_count == 350`. Also reads in-memory `group_states` rather than SQLite `mm_scan_cycles`. |

---

## 4. Separate Non-M02 Crypto Engines (3 Consecutive Cycles + Analysis Check)

> **Important architectural note:** There is **no HTTP endpoint** on `/api/v1/scanner/*` or `/api/v1/data-intelligence/*` to trigger a Crypto-only scan without also running Forex/MT5. Therefore, the three consecutive Crypto-only cycles below invoked the existing `MultiMarketIntelligenceEngine.scan_crypto_spot(max_batch=80)` and `scan_crypto_futures(max_batch=80)` methods directly against `E:\AI tool for tr\data\sqlite\trading_system.db`.

### Three Consecutive Crypto-Only `MultiMarketIntelligenceEngine` Cycles

| Cycle | Market / Provider | Scan ID | Start (UTC) | End (UTC) | Available | Scanned | OK | Stale | Fail | Skipped | Duration (ms) | 10-Sym Match | Error |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 1 | `CRYPTO_SPOT` (`binance_spot_public`) | `mm-spot-ac1d8b03` | `14:58:34.639769Z` | `14:59:06.549766Z` | 1,393 | 80 | 80 | 0 | 0 | 1,313 | 31,910.0 | **9/10** (missing `1INCHUSDT`) | `None` |
| 1 | `CRYPTO_FUTURES` (`binance_futures_public`) | `mm-fut-2cb7a414` | `14:59:06.563821Z` | `14:59:15.849472Z` | 828 | 80 | 80 | 0 | 0 | 748 | 9,285.7 | **9/10** (missing `1INCHUSDT`) | `None` |
| 2 | `CRYPTO_SPOT` (`binance_spot_public`) | `mm-spot-13109655` | `14:59:17.873395Z` | `14:59:25.929415Z` | 1,393 | 80 | 80 | 0 | 0 | 1,313 | 8,056.0 | **9/10** (missing `1INCHUSDT`) | `None` |
| 2 | `CRYPTO_FUTURES` (`binance_futures_public`) | `mm-fut-253b8e15` | `14:59:25.953862Z` | `14:59:30.374326Z` | 828 | 80 | 80 | 0 | 0 | 748 | 4,420.5 | **9/10** (missing `1INCHUSDT`) | `None` |
| 3 | `CRYPTO_SPOT` (`binance_spot_public`) | `mm-spot-8ccdd48a` | `14:59:32.414234Z` | `14:59:50.027533Z` | 1,393 | 80 | **80*** | 0 | **1** | 1,313 | 17,613.3 | **9/10*** (missing `1INCHUSDT`) | `ReadTimeout: ` |
| 3 | `CRYPTO_FUTURES` (`binance_futures_public`) | `mm-fut-944717ed` | `14:59:50.042259Z` | `14:59:55.015505Z` | 828 | 80 | 80 | 0 | 0 | 748 | 4,973.2 | **9/10** (missing `1INCHUSDT`) | `None` |

*\***Real Bug Caught in Cycle 3 (`mm-spot-8ccdd48a`):** `fetch_24hr_tickers()` threw `ReadTimeout`, yet `multi_market.py:1029-1032` incremented `st.failed += 1` **without resetting** `st.total_scanned`, `st.succeeded`, `st.stale`, or `st.skipped` from Cycle 2. As a result, SQLite `mm_scan_cycles` recorded `total_scanned=80, succeeded=80, failed=1, error="ReadTimeout: "`, and `BTCUSDT` retained Cycle 2's exact snapshot (`46196.1` @ `2026-12-20T14:59:19.007000+00:00`).*

*Why `1INCHUSDT` was missing from all 3 cycles (`9/10`):* `CORE_CRYPTO_WATCH` is `('BTCUSDT','ETHUSDT','BNBUSDT','SOLUSDT','XRPUSDT','ADAUSDT','DOGEUSDT','AVAXUSDT','LINKUSDT','DOTUSDT')` — `1INCHUSDT` is not included and fell outside the top 80 USDT pairs by 24h quote volume.

*(Note: `MultiMarketIntelligenceEngine.scan_crypto_spot/futures` also perform **0** TA, **0** pattern detection, and **0** signal generation inside those scan calls. `scan_crypto_futures` also stores `mid=mark_px` without `bid`/`ask` in `mm_scan_results`.)*

### Per-Symbol TA / MTF / Pattern Diagnostic (`/api/v1/analysis/*`, Separate From M02)

Tested across all 10 symbols × both providers (**79/80 HTTP `200`**; only `AVAXUSDT` Spot `indicators` hit transient `HTTP 502 PROVIDER_DISCONNECTED` timeout). All indicators computed across 10 indicator engines (`SMA, EMA, RSI, MACD, ADX, ATR, BOLLINGER_BANDS, SUPERTREND, ICHIMOKU, VWAP`) on `H1` (`count=120`) and MTF evaluated across `D1, H4, H1, M15` (`missing_timeframes=[]`).

| Symbol | Prov | H1 RSI | H1 MACD | H1 ADX | H1 ATR | H1 Confluence | MTF Agreement (Conflict) | CS Patterns | Formations |
|---|---|---:|---:|---:|---:|---|---|---:|---:|
| `BTCUSDT` | Spot | 42.05 | -74.45 | 20.78 | 375.95 | `BEARISH` (60.0) | `BEARISH` (`true`) | 113 | 2 |
| `BTCUSDT` | Fut | 42.52 | -74.83 | 21.19 | 385.50 | `BEARISH` (60.0) | `BEARISH` (`true`) | 107 | 2 |
| `ETHUSDT` | Spot | 38.99 | -0.87 | 18.57 | 15.24 | `BEARISH` (70.0) | `BEARISH` (`true`) | 111 | 3 |
| `ETHUSDT` | Fut | 38.92 | -0.87 | 18.38 | 15.70 | `BEARISH` (70.0) | `BEARISH` (`true`) | 114 | 2 |
| `BNBUSDT` | Spot | 44.53 | -0.13 | 16.38 | 3.26 | `BEARISH` (60.0) | `BEARISH` (`true`) | 111 | 2 |
| `BNBUSDT` | Fut | 43.79 | -0.16 | 16.85 | 3.27 | `BEARISH` (60.0) | `BEARISH` (`true`) | 122 | 2 |
| `SOLUSDT` | Spot | 53.79 | 0.21 | 21.74 | 0.60 | `BULLISH` (70.0) | `NEUTRAL` (`true`) | 113 | 1 |
| `SOLUSDT` | Fut | 52.15 | 0.20 | 21.81 | 0.61 | `BULLISH` (60.0) | `NEUTRAL` (`true`) | 99 | 3 |
| `XRPUSDT` | Spot | 43.36 | -0.00105 | 18.76 | 0.00662 | `BEARISH` (60.0) | `BEARISH` (`true`) | 101 | 1 |
| `XRPUSDT` | Fut | 43.96 | -0.00105 | 18.66 | 0.00672 | `BEARISH` (50.0) | `BEARISH` (`true`) | 96 | 2 |
| `DOGEUSDT` | Spot | 45.03 | 0.000098 | 19.71 | 0.00058 | `BEARISH` (60.0) | `BEARISH` (`true`) | 112 | 1 |
| `DOGEUSDT` | Fut | 45.57 | 0.000102 | 20.16 | 0.00059 | `BEARISH` (60.0) | `BEARISH` (`true`) | 107 | 1 |
| `ADAUSDT` | Spot | 48.56 | -0.000045 | 20.74 | 0.00118 | `BULLISH` (40.0) | `BEARISH` (`true`) | 105 | 2 |
| `ADAUSDT` | Fut | 49.73 | -0.000044 | 22.47 | 0.00126 | `BULLISH` (50.0) | `BEARISH` (`true`) | 99 | 1 |
| `1INCHUSDT` | Spot | 49.53 | -0.0000065 | 20.20 | 0.00042 | **`BULLISH`** (40.0) | `BEARISH` (`true`) | 89 | 1 |
| `1INCHUSDT` | Fut | 49.64 | -0.0000097 | 18.40 | 0.00043 | **`BEARISH`** (60.0) | `BEARISH` (`true`) | 90 | 1 |
| `LINKUSDT` | Spot | 49.76 | 0.01242 | 17.56 | 0.06978 | `BULLISH` (40.0) | `BEARISH` (`true`) | 108 | 1 |
| `LINKUSDT` | Fut | 49.78 | 0.01249 | 19.06 | 0.07311 | `BULLISH` (40.0) | `BEARISH` (`true`) | 114 | 1 |
| `AVAXUSDT` | Spot | `HTTP 502` | — | — | — | `HTTP 502` | `BEARISH` (`false`) | 109 | 1 |
| `AVAXUSDT` | Fut | 39.98 | -0.01970 | 29.33 | 0.04930 | `BEARISH` (60.0) | `BEARISH` (`true`) | 115 | 1 |

Distinct indicator outputs (e.g., `1INCHUSDT` Spot `BULLISH` vs Futures `BEARISH`, `BTCUSDT` Spot `ATR=375.95` vs Futures `ATR=385.50`) confirm Spot and Futures candles were **never mixed**. Sample `BTCUSDT` Spot H1 formations returned: `DOUBLE_BOTTOM` (`FORMING`) and `DESCENDING_TRIANGLE`. Sample candlestick patterns included `THREE_WHITE_SOLDIERS` (`CONFIRMED`, `strength=0.85`).

---

## 5. SQLite Reconciliation (`E:\AI tool for tr\data\sqlite\trading_system.db`)

| Table | Count | Key Reconciliation Findings |
|---|---:|---|
| `m02_scanner_state` | `1` | `(id=1, universe_cursor=8149, batch_number=487, updated_at_utc='2026-12-20T15:04:06.730959+00:00')`. Cursor only; zero cycle history rows. |
| `m02_watchlists` | `3` | Default watchlists intact. |
| `mm_scan_cycles` | `93` | `CRYPTO_SPOT`: `32` (`1` error: `mm-spot-8ccdd48a ReadTimeout:`), `CRYPTO_FUTURES`: `32` (`0` errors), `FOREX_BIQUOTE`: `29` (`0` errors). All 6 new Crypto-only cycle IDs verified present. |
| `mm_scan_results` | `273` | `CRYPTO_SPOT`: `86` rows (**9/10** test symbols; `1INCHUSDT` absent), `CRYPTO_FUTURES`: `87` rows (**9/10** test symbols; `1INCHUSDT` absent), `FOREX_BIQUOTE`: `100` rows. Upserts by `(market_group, original_symbol)`. |
| `mm_analysis_snapshots` | `8` | `CRYPTO_SPOT`: 4 (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT` — all `decision=WAIT`), `FOREX`: 3, `METALS`: 1. **0** `CRYPTO_FUTURES` snapshots. |
| `mm_detected_patterns` | `315` | From startup scan (`14:35:25Z` – `14:35:43Z`): `CRYPTO_SPOT` **5** symbols (`BTCUSDT:28, ETHUSDT:31, 1INCHUSDT:22, BNBUSDT:28, SOLUSDT:23` = `132`), `CRYPTO_FUTURES` **2** symbols (`BTCUSDT:26, ETHUSDT:31` = `57`), `FOREX` (`100`), `MT5_BROKER` (`26`). Missing `XRPUSDT, DOGEUSDT, ADAUSDT, LINKUSDT, AVAXUSDT`. |
| `mm_unified_signals` | `24` | All Crypto Spot signals (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`) have `direction=WAIT`, `execution_eligible=0`, `calibrated_probability=None`. **0** `CRYPTO_FUTURES` signals. |
| `mm_opportunities` | `4` | Dropped from `8` (baseline) to `4` after background refresh (`15:01:51Z`) ran `DELETE FROM mm_opportunities` and skipped symbols whose Binance/biquote fetches threw transient errors (`BTCUSDT, ETHUSDT, SOLUSDT, GBPUSD`). |
| `m01_ingestion_checkpoints` | `848` | `146` distinct MT5 symbols (`M15=146`). **`USDT` checkpoints: `0`**. (`BTCL`, `BTCZ`, `BTCO` are MT5 equity ETFs.) |
| `mt5_synced_deals` | `27` | Unchanged from baseline. |
| `m19_trades` | `16` | Unchanged from baseline. |

### SQLite vs API `/api/v1/scanner/audit-summary` Reconciliation Mismatch

- Running FastAPI `/api/v1/scanner/audit-summary` returned in-memory `group_states` (`mm-spot-84b8104e` & `mm-fut-7453bca8` from `14:57:45Z`), **not** the newest SQLite `mm_scan_cycles` rows (`mm-spot-8ccdd48a`, `mm-fut-944717ed` from `14:59:32Z`–`14:59:55Z`).
- On `multi_market_groups`, the `MT5_BROKER` card reports **`failed: 0`** while `m02_mt5_scanner.data_failed_count` reports **`350`**.

---

## 6. Frontend Verification (`http://127.0.0.1:3000/scanner` → `/charts`)

Performed strictly read-only via browser subagent (0 console errors, 0 HTTP 4xx/5xx requests; host-verified origin `http://127.0.0.1:3000`). Host-verified screenshot: `C:/Users/palvi/.gemini/antigravity/brain/7a12617c-3b8e-412f-9f55-9a9d958bdbd6/browser_evidence/4daaf198-d264-41db-8802-ce6060ad351a/final_step_23.png` (showing live `BTCUSDT (M15)` `CRYPTO_FUTURES` chart with `200` bars, `Fresh: 0s`, `LIVE UPDATING`, `AUTO: STOPPED`, `MODE: DEMO`, `BAL: 96033.43 USD`).

| Requirement | Result | Evidence |
|---|---|---|
| Top KPI cards update live | PASS (MT5 only) | `WS LIVE`, `DISCOVERED / SCANNED: 13087 / 350`, `ACTIVE FOREX: 0`, `ACTIVE CRYPTO: 0`, `STALE / WIDE SPREAD: 0 / 0`, `CLOSED / UNTRADEABLE` ticked live (`60 / 350` → `208 / 350` → `84 / 350`), `SCAN DURATION` ticked `1078.69–1679.03 ms`. |
| Binance Spot vs Futures separately identifiable | PARTIAL | Multi-Market cards separate `CRYPTO_SPOT (binance_spot_public)` (`1393 / 80 OK / 0 stale / 0 fail / 1313 skip`) and `CRYPTO_FUTURES (binance_futures_public)` (`828 / 80 OK / 0 stale / 0 fail / 748 skip`). Pattern Scanner table column distinguishes `CRYPTO_SPOT (binance_spot_public)` vs `CRYPTO_FUTURES (binance_futures_public)`, **but** its Market dropdown merges both into a single `"Crypto"` option. |
| Crypto-only filter works | **FAIL** (AG Grid) | Selecting `CRYPTO` in the M02 Category dropdown or `ALL CRYPTO` in `GlobalMarketSelector` returns **`0` rows (`"No Rows To Show"`)** — Binance Spot/Futures never appear in the M02 AG Grid. |
| Analysis distinguishable from discovery | **FAIL** (Cards) | Multi-Market breakdown cards show `Discovered / Scanned / OK / Stale / Failed / Skipped` only — **no TA-analyzed, pattern, or signal counts**. Pattern Scanner stats (`Supported: 16003 · Scanned: 11 · Waiting: 15992 · Stale: 4 · Detected: 315 · Bullish: 133 · Bearish: 141 · Confirmed: 149 · Unconfirmed: 157 · Invalidated: 9`) mix Crypto, Forex, and MT5 together. |
| Clicking instrument preserves provider & timeframe | PASS (Pattern Scanner) | Spot click → `/charts?symbol=BTCUSDT&provider=binance_spot_public&market=CRYPTO_SPOT&timeframe=M15&loadPatterns=1` (`200` bars, `EXCHANGE_BASE`, `WS: live`, `10` patterns). Futures click → `/charts?symbol=BTCUSDT&provider=binance_futures_public&market=CRYPTO_FUTURES&timeframe=M15&loadPatterns=1` (`200` bars, `EXCHANGE_FUTURES_CONTRACTS`, `REST_FALLBACK: polling_live`, `8` patterns). |
| Current data freshness visible | PARTIAL | AG Grid shows `Last Tick (UTC)` & `Fresh (s)` (MT5 weekend rows: `139566–146823s`). Pattern Scanner table rows have **no timestamp or age column** (only optional `(STALE)` suffix). `/charts` displays live `Fresh: 0s` / `1s`. |
| Provider errors surfaced in UI | PASS | `FOREX_BIQUOTE` transiently showed `Failed: 1` and `ReadTimeout:` in red on its card during live updates. |

---

## 7. Summary of All Defects & Gaps Found

1. **M02 is MT5-only with hardcoded zero analysis (`CRITICAL`):** `scanner/registry.py:48-50`, `scanner/engine.py:173-346`, `scanner_routes.py:235-259`. M02 cannot scan Binance Spot/Futures and hardcodes `analysis_completed_count = 0`.
2. **Stale counters persisted on exception (`HIGH`):** `multi_market.py:1029-1032` (`scan_crypto_spot`) does not reset `total_scanned`/`succeeded`/`stale`/`skipped` on `ReadTimeout`, persisting misleading `scanned=80, ok=80, failed=1, error="ReadTimeout: "` rows in `mm_scan_cycles` (`mm-spot-8ccdd48a`).
3. **Destructive `DELETE FROM mm_opportunities` on partial refresh (`MEDIUM`):** `multi_market.py:824` replaced `8` ranked opportunities with `4` when 4 symbols hit transient fetch errors during background refresh.
4. **No Crypto-only scan API endpoint & missing `1INCHUSDT` (`MEDIUM`):** `POST /api/v1/data-intelligence/multi-market/refresh` forces Forex/MT5 alongside Crypto; `POST /api/v1/scanner/patterns/scan` scans a hardcoded 11-symbol mixed list (`5` Spot, `2` Futures, `3` Forex, `1` MT5). `1INCHUSDT` is absent from `CORE_CRYPTO_WATCH` (`9/10` coverage in `mm_scan_results`).
5. **Audit-summary counter mismatch (`MEDIUM`):** `/api/v1/scanner/audit-summary` reports `MT5_BROKER failed: 0` when `m02_mt5_scanner.data_failed_count == 350`, and reads in-memory `group_states` rather than SQLite `mm_scan_cycles`.
6. **Frontend Crypto filter & freshness gaps on `/scanner` (`MEDIUM`):** AG Grid `CRYPTO` filter shows `0` rows; Pattern Scanner merges Spot/Futures in one `"Crypto"` dropdown option and omits per-row timestamp/freshness age; Multi-Market cards omit TA-analyzed/pattern/signal counts.
7. **Environmental / Network:** Intermittent Windows DNS failures (`[Errno 11001] getaddrinfo failed`) caused HTTP `502` bursts across Run 1 (`78` Candle + `11` Tick errors), Run 2 (`AVAXUSDT` Futures `M15–D1`), and TA check (`AVAXUSDT` Spot `indicators`). `binance_futures_public` operates on `REST_FALLBACK` (`ws=False`).

---

## 8. Recommended Next Actions (Not Executed — Audit Only)

1. Connect M02 (or a unified Crypto-only worker route) to `binance_spot_public` and `binance_futures_public` with explicit `provider` + `market` filtering, live candle fetch, real TA/pattern/signal stage counters (removing hardcoded `0`), and persistent `m02_scan_cycles` SQLite history.
2. Reset `st.total_scanned = st.succeeded = st.stale = st.skipped = 0` inside the `except` block of `scan_crypto_spot`, `scan_crypto_futures`, and `scan_forex_biquote`, and avoid wiping `mm_opportunities` rows whose symbol fetch failed transiently (mark stale instead).
3. Fix `/api/v1/scanner/audit-summary` so `MT5_BROKER.failed` matches `m02_mt5_scanner.data_failed_count` and reconcile card counters with SQLite `mm_scan_cycles`.
4. Split `/scanner` Pattern Scanner dropdown into `CRYPTO_SPOT` and `CRYPTO_FUTURES`, add per-row timestamp/freshness age, and expose Binance Spot/Futures rows in the main scanner table when filtering `CRYPTO`.
