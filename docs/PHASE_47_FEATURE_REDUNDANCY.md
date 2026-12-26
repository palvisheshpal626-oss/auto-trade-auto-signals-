# Phase 47 — Feature Redundancy

**Generated (UTC):** `2026-12-26T04:19:23.698192+00:00`

Detected **`6`** pairs with `|Spearman| >= 0.85`:

| Feature A | Feature B | Spearman |
|---|---|---|
| `ret_24` | `mom_x_vol` | 0.9664 |
| `rel_vol_causal` | `vol_z_causal` | 0.9541 |
| `ret_1` | `body_ratio` | 0.9466 |
| `atr_pct` | `vol_24` | 0.9092 |
| `ret_24` | `ema_spread` | 0.8969 |
| `ema_spread` | `mom_x_vol` | 0.8594 |

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
