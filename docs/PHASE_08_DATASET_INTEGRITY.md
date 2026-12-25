# Phase 08 — Dataset Integrity
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- Built strictly from unlocked DuckDB backup (`430,423` real Binance USD-M Futures candles across 5 majors × H1/H4). Zero synthetic observations.
- `total_samples = 33118`, `LONG = 16559`, `SHORT = 16559`.
