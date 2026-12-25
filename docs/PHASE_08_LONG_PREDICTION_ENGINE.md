# Phase 08 — Specialized LONG Prediction Engine
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


`n_total=16559`, `n_train=9935`, `n_test=3276`, `embargo=36`, `test_all_exp_r_1x=-0.2326R`, `mean_mae=1.135R`, `p90_mae=1.852R`, `mean_mfe=1.172R`.

| Model | ROC-AUC | PR-AUC | Brier | BSS | ECE | Calibration | Top-20% WR | Top-20% E[R] (1x) | Top-20% E[R] (2x) |
|---|---|---|---|---|---|---|---|---|---|
| `BASE_RATE` | 0.5000 | 0.3144 | 0.2166 | -0.0049 | 0.0326 | `CALIBRATION_UNAVAILABLE` | 43.82% | +0.1182R | -0.0399R |
| `LOGISTIC_REG` | 0.5333 | 0.3433 | 0.2163 | -0.0036 | 0.0353 | `CALIBRATION_UNAVAILABLE` | 35.27% | -0.1261R | -0.2532R |
| `RANDOM_FOREST` | 0.5367 | 0.3492 | 0.2161 | -0.0027 | 0.0376 | `CALIBRATION_UNAVAILABLE` | 36.64% | -0.1193R | -0.2856R |
| `HIST_GB` | 0.5193 | 0.3365 | 0.2186 | -0.0141 | 0.0418 | `CALIBRATION_UNAVAILABLE` | 34.50% | -0.1760R | -0.3306R |
| `LIGHTGBM_CLF` | 0.5188 | 0.3312 | 0.2185 | -0.0134 | 0.0409 | `CALIBRATION_UNAVAILABLE` | 32.98% | -0.2182R | -0.3670R |
| `XGBOOST_CLF` | 0.5237 | 0.3402 | 0.2179 | -0.0110 | 0.0413 | `CALIBRATION_UNAVAILABLE` | 33.59% | -0.2027R | -0.3548R |
| `RIVER_ONLINE (NAIVE_LEAKED!)` | 0.6305 | 0.4536 | 0.2049 | +0.0492 | 0.0210 | `CALIBRATED_POSITIVE_SKILL` | 49.62% | +0.2801R | +0.1396R |

`LGBMRegressor` (`E[net_r]`): Spearman `+0.0729` (`p=0.0`), Top-20% `1x = -0.1312R`.
