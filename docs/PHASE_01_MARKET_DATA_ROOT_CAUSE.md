# PHASE 01 — MARKET DATA ROOT CAUSE

## Confirmed Root Causes for `WS_LIVE` + Hundreds of Stale Symbols

1. **WebSocket Subscription Scope vs. Stage B 6h Coverage Definition:**
   - `BinanceFuturesWSManager` subscribes to `12` priority symbols (to respect official Binance connection limits) and accurately reports `WS_LIVE` for that socket.
   - Meanwhile `/api/v1/crypto-futures/coverage` defines `stale_count` as historically analyzed symbols whose **Stage B multi-timeframe analysis** is older than `6h` (`21,600s`).
   - With `10` symbols scanned every `180s` and `3` slots pinned to priority symbols (`BTCUSDT`, `ETHUSDT`, `ZECUSDT`), only `7` rotating symbols advance per 3-minute cycle (`140` unique/hr → `~3.7h` theoretical sweep, longer when retries/latencies rise).
2. **Empty Exception Message on Failed Symbol (`PIPPINUSDT`):**
   - `cf_coverage_symbols` recorded `last_error: ""` because `str(exc)` was empty (e.g. bare `TimeoutError`).
   - **Repaired** in [engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/engine.py): `err_text = (str(exc).strip() or type(exc).__name__)[:180]`.
3. **Brittle 15-Call `Promise.all` Dashboard Refresh:**
   - **Repaired** in commit `717261f` ([page.tsx](file:///E:/AI%20tool%20for%20tr/frontend/src/app/crypto-futures/page.tsx)) using `Promise.allSettled`, `AbortController`, `12s` per-request timeouts, `reqSeqRef`, and `inFlightRef`.
4. **Heavy API Polling Payloads:**
   - `opportunity-view?include_history=true&limit_signals=500` returns **`5,051,800` bytes (`5.05 MB`)**; `overview` returns **`736,668` bytes (`737 KB`)**.
5. **Cross-Provider / Contradictory Calibration & Freshness Metadata:**
   - **Repaired** via [data_quality.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/data_quality.py) (canonical identity, per-component timeframe-aware freshness SLAs, transparent Data Quality Score) and `format_calibration_rejection_reason()` in [signal_store.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/signal_store.py).
