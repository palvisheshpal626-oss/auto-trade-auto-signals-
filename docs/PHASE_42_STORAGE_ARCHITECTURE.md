# Phase 42 — Storage Architecture

**Generated (UTC):** `2026-12-26T03:50:55.420989+00:00`

- **SQLite WAL (`trading_system.db`):** operational registries (`p41_blocker_registry`, `p35_learning_events`, `p42_download_jobs`, `p42_dataset_manifests`).
- **DuckDB (`research.duckdb`):** analytical OHLCV, funding, OI, and liquidation store (`92.26 MB`).
- **Parquet Zstd:** recommended normalized layout for future bulk `aggTrades` expansion once `E:` >= `30 GB` free.

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
