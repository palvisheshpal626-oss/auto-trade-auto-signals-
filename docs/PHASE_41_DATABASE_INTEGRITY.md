# Phase 41 — Database Integrity Verification

**Generated (UTC):** `2026-12-26T02:40:33.507212+00:00`  
**SQLite Database:** `data/sqlite/trading_system.db` (`PRAGMA quick_check` = **`ok`**)  
**Key SQLite Table Row Counts:**
- `cf_signals`: `2375`
- `cf_symbol_analyses`: `461`
- `cf_expired_signal_settlements`: `190` (unchanged; 0 rows deleted)
- `cf_learning_events` (legacy): `1`
- `p35_learning_events` (consumer `p41_backlog_reconciler`): `190` (`DATA_INSUFFICIENT=70`, `RESEARCH_ONLY=120`)
- `p41_blocker_registry`: `14`

**DuckDB Database:** `data/duckdb/research.duckdb`
- `cf_candles`: `612796`
- `cf_oi_history`: `29666`
- `cf_funding_history`: `25962`
- `cf_liquidations`: `8356`

## Safety Lock Verification
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
