# Phase 46 — Instrument Tournament

**Generated (UTC):** `2026-12-26T04:17:04.950015+00:00`

### H4_24h Tournament
**Test rows:** `7901` | **Horizon:** `6 bars`

| Strategy | n | WR (1x) | 1.0x | 1.5x | 2.0x | PF (1x) |
|---|---|---|---|---|---|---|
| `EMA_TREND_LONG` | 2350 | 0.4285 | -23.1 bps | -28.1 bps | -33.1 bps | 0.8086 |
| `EMA_TREND_SHORT` | 4179 | 0.4594 | 7.85 bps | 2.85 bps | -2.15 bps | 1.0757 |
| `MEAN_REV_LONG` | 970 | 0.5021 | -43.69 bps | -48.69 bps | -53.69 bps | 0.7366 |
| `MEAN_REV_SHORT` | 775 | 0.5406 | -20.27 bps | -25.27 bps | -30.27 bps | 0.8603 |
| `DONCHIAN_BREAK_LONG` | 292 | 0.4315 | -11.24 bps | -16.24 bps | -21.24 bps | 0.9172 |
| `DONCHIAN_BREAK_SHORT` | 379 | 0.4142 | -25.54 bps | -30.54 bps | -35.54 bps | 0.8073 |
> **Scientific Caveat:** Exploratory OOS tournament across 10 correlated Tier-1 coins tested 18 strategy×timeframe combinations on the same historical test period (macro-regime & cross-asset correlation apply; funding excluded). **Not** independently validated — classified `HISTORICALLY_PROMISING` only, `0` promoted.

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
