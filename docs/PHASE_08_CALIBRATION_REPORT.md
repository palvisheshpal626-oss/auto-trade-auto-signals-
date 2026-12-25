# Phase 08 — Calibration Report
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- All `LONG_SPECIALIZED` static classifiers: **`CALIBRATION_UNAVAILABLE`** (`BSS < 0`).
- `POOLED_WITH_DIRECTION` static classifiers: `BSS` between **`+0.0005`** (`RANDOM_FOREST`) and **`+0.0011`** (`LOGISTIC_REG`, `HIST_GB`).
- `RIVER_DELAYED`: **`CALIBRATION_UNAVAILABLE`** (`BSS -0.0227` to `-0.0829`).
- None are promoted for live execution (`auto_promotion_applied = false`).
