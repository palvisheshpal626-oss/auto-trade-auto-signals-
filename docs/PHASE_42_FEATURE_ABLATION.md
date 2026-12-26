# Phase 42 — Causal Feature Ablation Experiments

**Generated (UTC):** `2026-12-26T03:50:55.420989+00:00`

Fixed chronological OOS test set (`22,237` rows, 24h embargo, top 20% selectivity, 1.0x = 10 bps):

| Feature Group | # Feat | LONG AUC | LONG BSS | LONG Net (bps) | SHORT AUC | SHORT BSS | SHORT Net (bps) |
|---|---|---|---|---|---|---|---|
| `A_price_only` | 6 | 0.5328 | 0.00066 | -18.52 bps | 0.5377 | 0.0006 | -10.85 bps |
| `B_price_volume` | 8 | 0.5281 | 4e-05 | -10.63 bps | 0.5363 | 0.00015 | -8.33 bps |
| `C_price_vol_structure` | 13 | 0.5205 | -0.00509 | -6.95 bps | 0.531 | -0.00446 | -5.63 bps |
| `D_combined_h1_h4_causal` | 15 | 0.5109 | -0.0091 | -11.82 bps | 0.5227 | -0.00866 | -9.75 bps |

**Honest Finding:** Simple `A_price_only` had the highest OOS AUC (`0.5328` LONG / `0.5377` SHORT) and slightly positive BSS; adding unselective volume/indicator/H4 features slightly degraded AUC. **All 4 groups remained negative net of 10 bps fees** (`NO_VERIFIED_ECONOMIC_IMPROVEMENT`).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
