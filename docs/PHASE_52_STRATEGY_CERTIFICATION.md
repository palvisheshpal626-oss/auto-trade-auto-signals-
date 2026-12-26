# Phase 52 — Strategy Certification

**Generated (UTC):** `2026-12-26T04:55:16.696721+00:00`

| Strategy | Mean Net (1x) | Folds+ (1x) | Folds+ (2x) | Certification | Blockers |
|---|---|---|---|---|---|
| `EMA_TREND_LONG` | -13.89 bps | 1/4 | 1/4 | **`REJECTED`** | `NON_POSITIVE_INDEPENDENT_EXPECTANCY, NOT_COST_ROBUST_AT_2X, INSUFFICIENT_INDEPENDENT_EVENTS_4_LT_30, CALIBRATED_PROBABILITY_UNAVAILABLE` |
| `EMA_TREND_SHORT` | -7.03 bps | 2/4 | 1/4 | **`REJECTED`** | `NON_POSITIVE_INDEPENDENT_EXPECTANCY, NOT_COST_ROBUST_AT_2X, INSUFFICIENT_INDEPENDENT_EVENTS_4_LT_30, CALIBRATED_PROBABILITY_UNAVAILABLE` |
| `MEAN_REV_LONG` | 29.76 bps | 3/4 | 2/4 | **`REJECTED`** | `INSUFFICIENT_INDEPENDENT_EVENTS_4_LT_30, CALIBRATED_PROBABILITY_UNAVAILABLE` |
| `DONCHIAN_BREAK_SHORT` | -6.99 bps | 2/4 | 1/4 | **`REJECTED`** | `NON_POSITIVE_INDEPENDENT_EXPECTANCY, NOT_COST_ROBUST_AT_2X, INSUFFICIENT_INDEPENDENT_EVENTS_4_LT_30, CALIBRATED_PROBABILITY_UNAVAILABLE` |

Certified count: **`0`** (`ZERO_VALIDATED_COST_ROBUST_STRATEGIES`).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
