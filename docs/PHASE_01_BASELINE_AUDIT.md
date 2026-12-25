# PHASE 01 — BASELINE AUDIT

**Project:** `E:\AI tool for tr`  
**Git Branch / Base Commit:** `fix/cf-signal-clarity-and-performance` (`717261fad8d2d7b14d7ad56ed22c2788888bfc3e`)  
**Snapshot Time (UTC):** `2026-12-25T03:58:18.718843+00:00`  
**Pre-Change Backup:** `E:\AI tool for tr\data\backups\pre_cf_clarity_20261225_092312\trading_system.db` (`171,003,904` bytes)

## 1. Host & Runtime Telemetry

| Metric | Measured Value |
|---|---|
| Python Production Runtime | `3.13.17` |
| CPU Utilization | `9.6%` |
| RAM Used / Total | `11.37 GB / 15.23 GB` (`74.6%`) |
| Disk `E:` Free / Total | **`4.62 GB / 97.65 GB`** *(operational warning: low free disk space!)* |
| Backend Health (`:8000`) | `HTTP 200` (`3,416` B on `/api/v1/system/status`) |
| Binance Futures Execution | `environment=DISABLED`, `capability=DATA_ONLY`, `real_trading_authorized=false` |

## 2. Live Database & Scanner Baseline

- **Scan Cycles Total:** `148` (first `2026-12-22T20:10:47Z`, latest `2026-12-25T03:56:51Z`).
- **Last 3 Consecutive Cycles (`10/10 OK`, `0` failed, `ws_connected=1`):**
  - `cf-55816cde3d` (`03:49:56Z`): `27,234.1 ms`, `9` created, `7` dedup
  - `cf-8524698967` (`03:53:23Z`): `27,552.6 ms`, `13` created, `8` dedup
  - `cf-51c61d1333` (`03:56:51Z`): `43,910.4 ms`, `8` created, `15` dedup
- **Universe Screen (`cf_universe_screen`):** `517 / 517` (`100.0%`).
- **Historical Coverage (`cf_coverage_symbols`):** `413` (`410 OK`, `2 STALE` [`AGLDUSDT`, `WETUSDT`], `1 FAILED` [`PIPPINUSDT`, empty `last_error`]).
- **Fresh Within 6h Window (`coverage` API):** `30` fresh, `382` stale (`>6h`), `487` remaining (`estimated_remaining_sweep_sec = 2,603.5s`).
- **Signals (`cf_signals`):** `1,654` total (`LONG`: `20` ACTIVE, `156` EXPIRED, `18` REJECTED, `34` SL_HIT, `37` TP2_HIT; `SHORT`: `3` ACTIVE, `86` EXPIRED, `3` REJECTED, `36` SL_HIT, `3` TP2_HIT; `WAIT`: `1,210` EXPIRED, `48` WAITING_FOR_CONFIRMATION).
- **DuckDB Backup (`research.duckdb`):** `cf_candles=430,423`, `cf_funding_history=17,316`, `cf_oi_history=12,628`, `cf_liquidations=4,277`.
- **Historical Preservation:** `mt5_synced_deals=27`, `m19_trades=16`, `m19_orders=28`, `exch_orders=0`, `cf_expired_signal_settlements=190`.
- **Active Conflicts (`/conflicts` API):** `0` (`same_tf=0`, `cross_tf=0`).
