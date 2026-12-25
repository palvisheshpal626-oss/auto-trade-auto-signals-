# Phase 36 Baseline Audit

**Engine Version:** `cf-trading-journal-v36.0.0`
**Generated (UTC):** `2026-12-25T13:24:47.836685+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Binance Authenticated History:** **`AUTHENTICATION_REQUIRED`** | **Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Phase 37:** Not started automatically.


Live SQLite audit across `118` tables (zero historical records altered or deleted):

| SQLite Table | Verified Row Count |
| :--- | ---: |
| `mt5_account_snapshots` | 1 |
| `mt5_sync_state` | 1 |
| `mt5_synced_deals` | 27 |
| `mt5_synced_history_orders` | 26 |
| `mt5_synced_pending_orders` | 0 |
| `mt5_synced_positions` | 0 |
| `m19_orders` | 28 |
| `m19_positions` | 13 |
| `m19_trades` | 16 |
| `m17_orders` | 60 |
| `m17_positions` | 20 |
| `m17_trades` | 32 |
| `exch_account_snapshots` | 0 |
| `exch_orders` | 0 |
| `exch_positions` | 0 |
| `exch_trades` | 0 |
| `cf_signals` | 2283 |
| `cf_expired_signal_settlements` | 190 |
| `cf_learning_events` | 1 |
| `m21_trade_intelligence` | 45 |
