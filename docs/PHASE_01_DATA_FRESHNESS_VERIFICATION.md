# PHASE 01 — DATA FRESHNESS VERIFICATION

Implemented independent per-component freshness classification in [data_quality.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/data_quality.py):

- **Explicit Timeframe/Data-Type SLAs (`FRESHNESS_SLA_SEC`):**
  - `tick`: `30s` | `orderbook`: `15s` | `trade_stream`: `30s`
  - `candle_M1`: `120s` | `candle_M5`: `600s` | `candle_M15`: `1,800s` | `candle_M30`: `3,600s`
  - `candle_H1`: `7,200s` | `candle_H4`: `28,800s` | `candle_D1`: `172,800s`
  - `funding`: `28,800s` (8h) | `open_interest`: `3,600s` | `analysis`: `21,600s` (6h Stage B SLA)
- **Explicit Statuses:** `LIVE`, `REST_FALLBACK`, `STALE`, `PARTIAL_DATA`, `DATA_UNAVAILABLE`, `MARKET_CLOSED`.
- **Never relabels stale data as `LIVE`.**
- **Data Quality Score:** Documented 9-component weights summing to `100.0`, with **`is_win_probability = False`** enforced explicitly.
