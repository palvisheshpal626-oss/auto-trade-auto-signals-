# Phase 08 — LightGBM Research
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- `LGBMClassifier` (`POOLED`): `ROC-AUC 0.5227`, `BSS +0.0009`, `Top-20% 1x -0.1157R`, `2x -0.2380R`.
- `LGBMRegressor` (`POOLED` `E[net_r]`): Spearman **`+0.2577`** (`p=0.0`), Top-20% `1x = -0.0128R`, `2x = -0.1062R`.
