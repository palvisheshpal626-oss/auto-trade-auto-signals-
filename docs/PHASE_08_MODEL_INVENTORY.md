# Phase 08 — Model Inventory
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- Benchmarked models (separately for `LONG`, `SHORT`, and `POOLED`): `BASE_RATE`, `LOGISTIC_REG`, `RANDOM_FOREST`, `HIST_GB`, `LIGHTGBM_CLF`, `XGBOOST_CLF`, `RIVER_ONLINE` (audited with delayed feedback), and `LGBMRegressor` (direct `E[net_r]`).
- Total dataset: **`33118`** samples (`LONG = 16559`, `SHORT = 16559`).
