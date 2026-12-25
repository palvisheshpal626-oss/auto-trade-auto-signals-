# Phase 11 — Model Prediction Correlation Matrix
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-ensemble-meta-v11.0.0` | **Generated:** `2026-12-25T04:44:41.139471+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

| Model | LR | RF | HGB | LGB | XGB |
|---|---|---|---|---|---|
| `LR` | 1.000 | 0.525 | 0.306 | 0.377 | 0.418 |
| `RF` | 0.525 | 1.000 | 0.526 | 0.724 | 0.789 |
| `HGB` | 0.306 | 0.526 | 1.000 | 0.583 | 0.563 |
| `LGB` | 0.377 | 0.724 | 0.583 | 1.000 | 0.822 |
| `XGB` | 0.418 | 0.789 | 0.563 | 0.822 | 1.000 |

Tree models trained on identical 16 OHLCV features are highly correlated (`LGB<->XGB = 0.822`, `RF<->XGB = 0.789`), explaining why adding more tree votes yields limited diversity.
