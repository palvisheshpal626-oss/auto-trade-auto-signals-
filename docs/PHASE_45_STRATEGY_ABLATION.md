# Phase 45 — Strategy Ablation

**Generated (UTC):** `2026-12-26T04:13:57.652838+00:00`

Full ablation table:

| Policy | n | WR (1x) | 1.0x | 1.5x | 2.0x | 3.0x | PF (1x) |
|---|---|---|---|---|---|---|---|
| `momentum_long` | 10869 | 0.4363 | -13.16 bps | -18.16 bps | -23.16 bps | -33.16 bps | 0.8763 |
| `ema_trend_long` | 9831 | 0.4082 | -26.85 bps | -31.85 bps | -36.85 bps | -46.85 bps | 0.7821 |
| `ema_trend_plus_overext_veto` | 9237 | 0.4016 | -33.51 bps | -38.51 bps | -43.51 bps | -53.51 bps | 0.7264 |
| `ema_trend_plus_calm_vol_veto` | 9404 | 0.3983 | -38.07 bps | -43.07 bps | -48.07 bps | -58.07 bps | 0.6912 |
| `ema_trend_plus_combined_veto` | 8939 | 0.3969 | -37.35 bps | -42.35 bps | -47.35 bps | -57.35 bps | 0.6939 |
| `mean_reversion_long` | 1269 | 0.5154 | -20.59 bps | -25.59 bps | -30.59 bps | -40.59 bps | 0.8713 |

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
