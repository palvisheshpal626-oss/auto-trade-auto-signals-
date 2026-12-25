# Phase 08 — Specialized SHORT Prediction Engine
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


`n_total=16559`, `n_train=9935`, `n_test=3276`, `embargo=36`, `test_all_exp_r_1x=-0.0006R`, `mean_mae=1.032R`, `p90_mae=1.724R`, `mean_mfe=1.355R`.

| Model | ROC-AUC | PR-AUC | Brier | BSS | ECE | Calibration | Top-20% WR | Top-20% E[R] (1x) | Top-20% E[R] (2x) |
|---|---|---|---|---|---|---|---|---|---|
| `BASE_RATE` | 0.5000 | 0.3877 | 0.2380 | -0.0027 | 0.0251 | `CALIBRATION_UNAVAILABLE` | 27.18% | -0.3495R | -0.5076R |
| `LOGISTIC_REG` | 0.5072 | 0.3885 | 0.2392 | -0.0076 | 0.0410 | `CALIBRATION_UNAVAILABLE` | 40.61% | +0.0585R | -0.0474R |
| `RANDOM_FOREST` | 0.5106 | 0.4041 | 0.2382 | -0.0035 | 0.0291 | `CALIBRATION_UNAVAILABLE` | 41.98% | +0.0677R | -0.0277R |
| `HIST_GB` | 0.5029 | 0.3940 | 0.2406 | -0.0136 | 0.0433 | `CALIBRATION_UNAVAILABLE` | 39.24% | +0.0095R | -0.0936R |
| `LIGHTGBM_CLF` | 0.5085 | 0.4021 | 0.2397 | -0.0097 | 0.0445 | `CALIBRATION_UNAVAILABLE` | 39.39% | +0.0115R | -0.0912R |
| `XGBOOST_CLF` | 0.5171 | 0.4055 | 0.2396 | -0.0095 | 0.0318 | `CALIBRATION_UNAVAILABLE` | 42.60% | +0.0807R | -0.0181R |
| `RIVER_ONLINE (NAIVE_LEAKED!)` | 0.6106 | 0.5016 | 0.2297 | +0.0324 | 0.0465 | `CALIBRATED_POSITIVE_SKILL` | 54.20% | +0.4757R | +0.3565R |

`LGBMRegressor` (`E[net_r]`): Spearman `+0.2091` (`p=0.0`), Top-20% `1x = -0.0246R`.
