# Phase 17 — Baseline & Forensic Audit

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


## Verified Live SQLite Baseline (Read-Only)
- `cf_signals`: **1921**
- `cf_expired_signal_settlements`: **190**
- `cf_loss_reflexions`: **71**
- `cf_learning_events`: **1**
- `cf_strategy_validations`: **100**

## Verified Unlocked DuckDB Backup
- Path: `E:\AI tool for tr\data\backups\pre_phase20_1_20261223_202003\research.duckdb`
- `cf_candles`: **430,423**
- `cf_funding_history`: **17,316**
- `cf_oi_history`: **12,628**
- `cf_liquidations`: **4,277**
- Prior branch base commit: `9a06ac9` (Phase 16 complete, clean tree).
