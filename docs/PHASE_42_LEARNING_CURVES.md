# Phase 42 — Historical Learning Curves (10%–100%)

**Generated (UTC):** `2026-12-26T03:50:55.420989+00:00`

Fixed chronological OOS test set (`22,237` rows, top 20% selectivity, 1.0x = 10 bps):

| Train Frac | Train Rows | LogReg AUC | LogReg BSS | LogReg Net (bps) | LGBM AUC | LGBM BSS | LGBM Net (bps) |
|---|---|---|---|---|---|---|---|
| `10pct` | 5,217 | 0.4792 | -0.07235 | -16.16 bps | 0.4736 | -0.1909 | -12.77 bps |
| `25pct` | 13,043 | 0.493 | -0.04415 | -22.31 bps | 0.4917 | -0.12542 | -19.72 bps |
| `50pct` | 26,086 | 0.5201 | -0.02257 | -5.27 bps | 0.4995 | -0.06466 | -1.87 bps |
| `75pct` | 39,129 | 0.5067 | -0.01786 | -7.55 bps | 0.4944 | -0.03965 | 7.68 bps |
| `100pct` | 52,173 | 0.5109 | -0.0091 | -11.82 bps | 0.5009 | -0.01824 | 13.17 bps |

**Conclusion:** Increasing raw OHLCV training rows alone did **not** yield positive cost-adjusted expectancy.

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
