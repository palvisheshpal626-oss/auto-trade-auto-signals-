# PHASE 01 — OPEN SOURCE EVALUATION

| Library / Repo | Purpose | Runtime | Status | Notes |
|---|---|---|---|---|
| `websockets` (existing) | Binance USD-M Futures WS streams | Py `3.13.17` | **RETAINED & REPAIRED** | Added jittered backoff & `30/30s` ping timeout. |
| `duckdb` (existing) | Columnar candle/funding/OI history | Py `3.13.17` | **RETAINED** | `430,423` candles, `17,316` funding, `12,628` OI, `4,277` liqs. |
| `pyportfolioopt 1.6.0` | HRP & Ledoit-Wolf portfolio allocation | Py `3.11.17` bridge | **INTEGRATED & VERIFIED** | Via `Py311QuantBridge` v`1.0.0` (`fallback: false`). |
| `ruptures v1.1.10` | Causal change-point detection | Py `3.11.17` bridge | **INTEGRATED & VERIFIED** | Via `Py311QuantBridge` v`1.0.0` (`fallback: false`). |
| `catboost 1.2.10` | Gradient boosted trees | Py `3.11.17` | **BENCHMARKED** | `LONG_CATBOOST_CLF` `AUC 0.5446`, `ER` `Spearman +0.0619`. |
| `CCXT` / `Cryptofeed` / `Polars` | Alternative data feeds / dataframes | Not installed | **DEFERRED** | Existing Binance REST/WS + DuckDB pipeline works; no duplicate engine added in Phase 01. |
