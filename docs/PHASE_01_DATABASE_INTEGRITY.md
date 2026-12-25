# PHASE 01 — DATABASE INTEGRITY

- **SQLite WAL Backup:** `E:\AI tool for tr\data\backups\pre_cf_clarity_20261225_092312\trading_system.db` (`171,003,904` bytes).
- **Historical Record Preservation (Verified Unchanged):**
  - `mt5_synced_deals`: `27`
  - `m19_trades`: `16`
  - `m19_orders`: `28`
  - `exch_orders`: `0`
  - `cf_expired_signal_settlements`: `190`
- **DuckDB Backup (`research.duckdb`):**
  - `cf_candles`: `430,423`
  - `cf_funding_history`: `17,316`
  - `cf_oi_history`: `12,628`
  - `cf_liquidations`: `4,277`
- **Zero Destructive Migrations:** All additions (`cf_expired_signal_settlements`, `cf_settlement_cursor`) are additive and preserve every existing table and row.
- **Operational Warning:** Host drive `E:` currently has **`4.62 GB` free / `97.65 GB` total**. Prune old backup copies manually before storing large future historical snapshots.
