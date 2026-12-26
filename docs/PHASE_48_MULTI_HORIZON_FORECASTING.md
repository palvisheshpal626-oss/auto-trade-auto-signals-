# Phase 48 — Multi Horizon Forecasting

**Generated (UTC):** `2026-12-26T04:23:55.180184+00:00`

### 4h Horizon
**Train:** `52,258` | **Test:** `22,372`

| Side | Model | AUC | BSS | WR (1x) | Net 1.0x | Net 2.0x | PF (1x) |
|---|---|---|---|---|---|---|---|
| `LONG` | `logreg` | 0.5303 | 0.00298 | 0.4822 | -12.72 bps | -22.72 bps | 0.8066 |
| `LONG` | `lightgbm` | 0.5339 | 0.00433 | 0.4847 | -10.99 bps | -20.99 bps | 0.8141 |
| `LONG` | `xgboost` | 0.5338 | 0.00372 | 0.4809 | -13.15 bps | -23.15 bps | 0.7858 |
| `LONG` | `random_forest` | 0.5371 | 0.00557 | 0.4914 | -12.44 bps | -22.44 bps | 0.8014 |
| `LONG` | `equal_ensemble` | 0.5366 | 0.00509 | 0.4889 | -12.35 bps | -22.35 bps | 0.8038 |
| `SHORT` | `logreg` | 0.5357 | 0.00037 | 0.4565 | -15.76 bps | -25.76 bps | 0.7413 |
| `SHORT` | `lightgbm` | 0.5384 | 0.00392 | 0.4617 | -12.0 bps | -22.0 bps | 0.7837 |
| `SHORT` | `xgboost` | 0.5399 | 0.00464 | 0.4664 | -11.91 bps | -21.91 bps | 0.7826 |
| `SHORT` | `random_forest` | 0.5415 | 0.00567 | 0.4695 | -15.59 bps | -25.59 bps | 0.7245 |
| `SHORT` | `equal_ensemble` | 0.5408 | 0.00481 | 0.4621 | -14.38 bps | -24.38 bps | 0.7525 |

### 24h Horizon
**Train:** `52,258` | **Test:** `22,272`

| Side | Model | AUC | BSS | WR (1x) | Net 1.0x | Net 2.0x | PF (1x) |
|---|---|---|---|---|---|---|---|
| `LONG` | `logreg` | 0.5375 | -0.00204 | 0.5246 | -12.57 bps | -22.57 bps | 0.8629 |
| `LONG` | `lightgbm` | 0.5194 | -0.00459 | 0.5149 | -6.38 bps | -16.38 bps | 0.9388 |
| `LONG` | `xgboost` | 0.5181 | -0.00407 | 0.5030 | -4.22 bps | -14.22 bps | 0.9578 |
| `LONG` | `random_forest` | 0.5214 | -0.00049 | 0.5008 | 0.53 bps | -9.47 bps | 1.0058 |
| `LONG` | `equal_ensemble` | 0.5241 | -0.00114 | 0.5181 | 2.08 bps | -7.92 bps | 1.0222 |
| `SHORT` | `logreg` | 0.5428 | -0.00194 | 0.5176 | -5.09 bps | -15.09 bps | 0.964 |
| `SHORT` | `lightgbm` | 0.54 | 0.00172 | 0.5217 | 4.58 bps | -5.42 bps | 1.0381 |
| `SHORT` | `xgboost` | 0.54 | 0.00163 | 0.5270 | 9.96 bps | -0.04 bps | 1.0835 |
| `SHORT` | `random_forest` | 0.5348 | 0.00191 | 0.5163 | -6.03 bps | -16.03 bps | 0.9535 |
| `SHORT` | `equal_ensemble` | 0.5417 | 0.00288 | 0.5246 | -3.24 bps | -13.24 bps | 0.9745 |

### 72h Horizon
**Train:** `52,258` | **Test:** `22,032`

| Side | Model | AUC | BSS | WR (1x) | Net 1.0x | Net 2.0x | PF (1x) |
|---|---|---|---|---|---|---|---|
| `LONG` | `logreg` | 0.5475 | -0.00342 | 0.5035 | -4.95 bps | -14.95 bps | 0.9725 |
| `LONG` | `lightgbm` | 0.5432 | -0.00626 | 0.4963 | 31.11 bps | 21.11 bps | 1.2102 |
| `LONG` | `xgboost` | 0.5473 | -0.00523 | 0.4926 | 34.1 bps | 24.1 bps | 1.2399 |
| `LONG` | `random_forest` | 0.5527 | -0.00178 | 0.4897 | 56.87 bps | 46.87 bps | 1.4216 |
| `LONG` | `equal_ensemble` | 0.549 | -0.00136 | 0.4897 | 25.62 bps | 15.62 bps | 1.1787 |
| `SHORT` | `logreg` | 0.5492 | -0.00541 | 0.5795 | 10.89 bps | 0.89 bps | 1.0576 |
| `SHORT` | `lightgbm` | 0.5451 | -0.00787 | 0.5740 | 23.21 bps | 13.21 bps | 1.1348 |
| `SHORT` | `xgboost` | 0.5476 | -0.00736 | 0.5779 | 26.78 bps | 16.78 bps | 1.1543 |
| `SHORT` | `random_forest` | 0.5561 | -0.00334 | 0.5984 | 34.92 bps | 24.92 bps | 1.2005 |
| `SHORT` | `equal_ensemble` | 0.5511 | -0.00316 | 0.5829 | 24.24 bps | 14.24 bps | 1.1368 |

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
