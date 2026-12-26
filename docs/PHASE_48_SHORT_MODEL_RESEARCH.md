# Phase 48 — Short Model Research

**Generated (UTC):** `2026-12-26T04:23:55.180184+00:00`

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

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
