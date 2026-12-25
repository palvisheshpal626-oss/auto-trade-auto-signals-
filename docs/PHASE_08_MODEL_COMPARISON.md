# Phase 08 — Model Comparison Summary (`POOLED`, `n_test = 6588`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


| Model | ROC-AUC | PR-AUC | Brier | BSS | Top-20% E[R] (1x) | Top-20% E[R] (2x) |
|---|---|---|---|---|---|---|
| `BASE_RATE` | 0.5000 | 0.3511 | 0.2278 | -0.0001 | -0.1211R | -0.2800R |
| `LOGISTIC_REG` | 0.5263 | 0.3684 | 0.2276 | +0.0011 | **+0.0062R** | -0.0990R |
| `RANDOM_FOREST` | 0.5154 | 0.3593 | 0.2277 | +0.0005 | -0.1136R | -0.2344R |
| `HIST_GB` | 0.5220 | 0.3671 | 0.2276 | +0.0011 | -0.0909R | -0.1974R |
| `LIGHTGBM_CLF` | 0.5227 | 0.3678 | 0.2276 | +0.0009 | -0.1157R | -0.2380R |
| `XGBOOST_CLF` | 0.5194 | 0.3709 | 0.2276 | +0.0009 | -0.0816R | -0.2058R |
| `RIVER_DELAYED (+36h)` | 0.5535 | 0.3879 | 0.2330 | -0.0227 | -0.0070R | N/A |
