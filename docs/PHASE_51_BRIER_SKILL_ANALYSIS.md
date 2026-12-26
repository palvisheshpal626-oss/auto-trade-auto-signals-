# Phase 51 — Brier Skill Analysis

**Generated (UTC):** `2026-12-26T04:48:58.416832+00:00`

### LONG
| Method | Brier | BSS | LogLoss | ECE (10-bin) | AUC |
|---|---|---|---|---|---|
| `base_rate_ref` | 0.249158 | 0.0 | 0.691463 | 0.022495 | 0.5 |
| `raw_logreg` | 0.249814 | -0.002633 | 0.692863 | 0.035505 | 0.5297 |
| `platt_scaling` | 0.249519 | -0.001449 | 0.692562 | 0.023754 | 0.5297 |
| `isotonic_regression` | 0.254633 | -0.021974 | 0.771638 | 0.034586 | 0.5276 |

### SHORT
| Method | Brier | BSS | LogLoss | ECE (10-bin) | AUC |
|---|---|---|---|---|---|
| `base_rate_ref` | 0.249948 | 0.0 | 0.693045 | 0.015728 | 0.5 |
| `raw_logreg` | 0.250695 | -0.002989 | 0.694648 | 0.035199 | 0.5367 |
| `platt_scaling` | 0.251175 | -0.004909 | 0.69616 | 0.017426 | 0.5367 |
| `isotonic_regression` | 0.25537 | -0.021693 | 0.772484 | 0.029719 | 0.5361 |

All fitted calibrators showed **negative BSS** vs frozen base-rate reference.

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
