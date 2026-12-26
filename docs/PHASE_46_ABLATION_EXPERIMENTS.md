# Phase 46 — Ablation Experiments

**Generated (UTC):** `2026-12-26T04:17:04.950015+00:00`

### H1_24h
**Test rows:** `22628` | **Horizon:** `24 bars`

| Strategy | n | WR (1x) | 1.0x | 1.5x | 2.0x | PF (1x) |
|---|---|---|---|---|---|---|
| `EMA_TREND_LONG` | 6584 | 0.4306 | -8.17 bps | -13.17 bps | -18.17 bps | 0.9301 |
| `EMA_TREND_SHORT` | 7652 | 0.4196 | -7.16 bps | -12.16 bps | -17.16 bps | 0.9387 |
| `MEAN_REV_LONG` | 537 | 0.5773 | 31.63 bps | 26.63 bps | 21.63 bps | 1.1993 |
| `MEAN_REV_SHORT` | 620 | 0.4790 | -79.79 bps | -84.79 bps | -89.79 bps | 0.6398 |
| `DONCHIAN_BREAK_LONG` | 908 | 0.4637 | 8.55 bps | 3.55 bps | -1.45 bps | 1.0789 |
| `DONCHIAN_BREAK_SHORT` | 934 | 0.4433 | -7.46 bps | -12.46 bps | -17.46 bps | 0.9384 |

### H4_24h
**Test rows:** `7901` | **Horizon:** `6 bars`

| Strategy | n | WR (1x) | 1.0x | 1.5x | 2.0x | PF (1x) |
|---|---|---|---|---|---|---|
| `EMA_TREND_LONG` | 2350 | 0.4285 | -23.1 bps | -28.1 bps | -33.1 bps | 0.8086 |
| `EMA_TREND_SHORT` | 4179 | 0.4594 | 7.85 bps | 2.85 bps | -2.15 bps | 1.0757 |
| `MEAN_REV_LONG` | 970 | 0.5021 | -43.69 bps | -48.69 bps | -53.69 bps | 0.7366 |
| `MEAN_REV_SHORT` | 775 | 0.5406 | -20.27 bps | -25.27 bps | -30.27 bps | 0.8603 |
| `DONCHIAN_BREAK_LONG` | 292 | 0.4315 | -11.24 bps | -16.24 bps | -21.24 bps | 0.9172 |
| `DONCHIAN_BREAK_SHORT` | 379 | 0.4142 | -25.54 bps | -30.54 bps | -35.54 bps | 0.8073 |

### D1_7d
**Test rows:** `2316` | **Horizon:** `7 bars`

| Strategy | n | WR (1x) | 1.0x | 1.5x | 2.0x | PF (1x) |
|---|---|---|---|---|---|---|
| `EMA_TREND_LONG` | 897 | 0.4192 | 35.4 bps | 30.4 bps | 25.4 bps | 1.1233 |
| `EMA_TREND_SHORT` | 1306 | 0.6286 | 228.98 bps | 223.98 bps | 218.98 bps | 1.9911 |
| `MEAN_REV_LONG` | 941 | 0.3634 | -181.09 bps | -186.09 bps | -191.09 bps | 0.584 |
| `MEAN_REV_SHORT` | 516 | 0.5988 | 83.53 bps | 78.53 bps | 73.53 bps | 1.3382 |
| `DONCHIAN_BREAK_LONG` | 85 | 0.4000 | 159.01 bps | 154.01 bps | 149.01 bps | 1.5023 |
| `DONCHIAN_BREAK_SHORT` | 120 | 0.6667 | 369.65 bps | 364.65 bps | 359.65 bps | 2.6242 |
> **Scientific Caveat:** Exploratory OOS tournament across 10 correlated Tier-1 coins tested 18 strategy×timeframe combinations on the same historical test period (macro-regime & cross-asset correlation apply; funding excluded). **Not** independently validated — classified `HISTORICALLY_PROMISING` only, `0` promoted.

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
