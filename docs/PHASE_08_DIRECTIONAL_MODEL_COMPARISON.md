# Phase 08 — Specialized vs Pooled Comparison
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


`POOLED_WITH_DIRECTION`: `n_total=33118`, `n_train=19870`, `n_test=6588`, `test_all_exp_r_1x=-0.1165R`.

| Model | ROC-AUC | PR-AUC | Brier | BSS | ECE | Calibration | Top-20% WR | Top-20% E[R] (1x) | Top-20% E[R] (2x) |
|---|---|---|---|---|---|---|---|---|---|
| `BASE_RATE` | 0.5000 | 0.3511 | 0.2278 | -0.0001 | 0.0037 | `CALIBRATION_UNAVAILABLE` | 35.31% | -0.1211R | -0.2800R |
| `LOGISTIC_REG` | 0.5263 | 0.3684 | 0.2276 | +0.0011 | 0.0040 | `CALIBRATED_POSITIVE_SKILL` | 38.88% | +0.0062R | -0.0990R |
| `RANDOM_FOREST` | 0.5154 | 0.3593 | 0.2277 | +0.0005 | 0.0046 | `CALIBRATED_POSITIVE_SKILL` | 35.99% | -0.1136R | -0.2344R |
| `HIST_GB` | 0.5220 | 0.3671 | 0.2276 | +0.0011 | 0.0038 | `CALIBRATED_POSITIVE_SKILL` | 36.22% | -0.0909R | -0.1974R |
| `LIGHTGBM_CLF` | 0.5227 | 0.3678 | 0.2276 | +0.0009 | 0.0045 | `CALIBRATED_POSITIVE_SKILL` | 36.22% | -0.1157R | -0.2380R |
| `XGBOOST_CLF` | 0.5194 | 0.3709 | 0.2276 | +0.0009 | 0.0052 | `CALIBRATED_POSITIVE_SKILL` | 37.28% | -0.0816R | -0.2058R |
| `RIVER_ONLINE (NAIVE_LEAKED!)` | 0.6073 | 0.4405 | 0.2224 | +0.0240 | 0.0237 | `CALIBRATED_POSITIVE_SKILL` | 48.29% | +0.2832R | +0.1633R |

Key honest finding: **On the 16 OHLCV-only features, specialized static `LONG` models had negative Brier Skill Score (`CALIBRATION_UNAVAILABLE`), whereas `POOLED_WITH_DIRECTION` achieved modest positive BSS (`+0.0005` to `+0.0011`) because doubling sample size reduced variance and captured the strong LONG vs SHORT base-rate difference (`31.44%` vs `38.77%`).**
