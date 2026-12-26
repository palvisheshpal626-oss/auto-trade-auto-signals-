# Phase 47 — Feature Ablation

**Generated (UTC):** `2026-12-26T04:19:23.698192+00:00`

| Feature Set | Model | AUC | BSS | WR (1x) | Net 1.0x | Net 2.0x | PF (1x) |
|---|---|---|---|---|---|---|---| 
| `A_price_baseline` | `logreg` | 0.5268 | 0.00154 | 0.5160 | -29.97 bps | -39.97 bps | 0.7744 |
| `A_price_baseline` | `lightgbm` | 0.5093 | -0.00289 | 0.4913 | -12.98 bps | -22.98 bps | 0.8689 |
| `A_price_baseline` | `hist_gb` | 0.5041 | -0.0023 | 0.4859 | -16.71 bps | -26.71 bps | 0.8307 |
| `B_reduced_nonredundant` | `logreg` | 0.4932 | -0.00597 | 0.4675 | -18.2 bps | -28.2 bps | 0.7608 |
| `B_reduced_nonredundant` | `lightgbm` | 0.4966 | -0.01302 | 0.4655 | -4.44 bps | -14.44 bps | 0.9504 |
| `B_reduced_nonredundant` | `hist_gb` | 0.504 | -0.0105 | 0.4723 | -3.96 bps | -13.96 bps | 0.956 |
| `C_all_16_alphas` | `logreg` | 0.5232 | -0.00515 | 0.5083 | -16.1 bps | -26.1 bps | 0.8251 |
| `C_all_16_alphas` | `lightgbm` | 0.5047 | -0.0124 | 0.4833 | -3.0 bps | -13.0 bps | 0.9678 |
| `C_all_16_alphas` | `hist_gb` | 0.5156 | -0.00843 | 0.4899 | -1.74 bps | -11.74 bps | 0.9819 |

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
