# Phase 46 — Long Strategy Discovery

**Generated (UTC):** `2026-12-26T04:17:04.950015+00:00`

### H1_24h Tournament
**Test rows:** `22628` | **Horizon:** `24 bars`

| Strategy | n | WR (1x) | 1.0x | 1.5x | 2.0x | PF (1x) |
|---|---|---|---|---|---|---|
| `EMA_TREND_LONG` | 6584 | 0.4306 | -8.17 bps | -13.17 bps | -18.17 bps | 0.9301 |
| `EMA_TREND_SHORT` | 7652 | 0.4196 | -7.16 bps | -12.16 bps | -17.16 bps | 0.9387 |
| `MEAN_REV_LONG` | 537 | 0.5773 | 31.63 bps | 26.63 bps | 21.63 bps | 1.1993 |
| `MEAN_REV_SHORT` | 620 | 0.4790 | -79.79 bps | -84.79 bps | -89.79 bps | 0.6398 |
| `DONCHIAN_BREAK_LONG` | 908 | 0.4637 | 8.55 bps | 3.55 bps | -1.45 bps | 1.0789 |
| `DONCHIAN_BREAK_SHORT` | 934 | 0.4433 | -7.46 bps | -12.46 bps | -17.46 bps | 0.9384 |
> **Scientific Caveat:** Exploratory OOS tournament across 10 correlated Tier-1 coins tested 18 strategy×timeframe combinations on the same historical test period (macro-regime & cross-asset correlation apply; funding excluded). **Not** independently validated — classified `HISTORICALLY_PROMISING` only, `0` promoted.

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
