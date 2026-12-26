# Phase 46 — Short Strategy Discovery

**Generated (UTC):** `2026-12-26T04:17:04.950015+00:00`

### D1_7d Tournament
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
