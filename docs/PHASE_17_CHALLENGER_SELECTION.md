# Phase 17 — Challenger Selection

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


| Strategy | OOS Trades | WR | 1.0x E[R] | 1.5x E[R] | 2.0x E[R] | 3.0x E[R] | Max DD (R) | Classification |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CF_TREND_FOLLOWING | 2867 | 32.33% | -0.0506 | -0.1098 | -0.169 | -0.2873 | 219.502 | REJECTED_NEGATIVE_EXPECTANCY |
| CF_MOMENTUM | 2885 | 31.92% | -0.0744 | -0.1371 | -0.1998 | -0.3253 | 229.485 | REJECTED_NEGATIVE_EXPECTANCY |
| CF_BREAKOUT_RETEST | 1735 | 33.37% | -0.0166 | -0.0769 | -0.1372 | -0.2579 | 81.448 | REJECTED_NEGATIVE_EXPECTANCY |
| CF_MEAN_REVERSION | 115 | 36.52% | 0.0245 | -0.0411 | -0.1068 | -0.238 | 20.783 | REJECTED_COST_FRAGILITY |
| CF_VOL_EXPANSION | 570 | 32.63% | -0.028 | -0.0817 | -0.1353 | -0.2426 | 70.682 | REJECTED_NEGATIVE_EXPECTANCY |
| CF_PULLBACK_CONTINUATION | 2613 | 31.34% | -0.0974 | -0.1605 | -0.2237 | -0.35 | 268.938 | REJECTED_NEGATIVE_EXPECTANCY |
| CF_RANGE_TRADING | 864 | 30.67% | -0.1304 | -0.1961 | -0.2618 | -0.3932 | 128.286 | REJECTED_NEGATIVE_EXPECTANCY |

- **`FROZEN_PROSPECTIVE_CHALLENGER`:** **`0`**
- **`REJECTED_COST_FRAGILITY`:** **`1`** (`CF_MEAN_REVERSION`)
- **`REJECTED_NEGATIVE_EXPECTANCY`:** **`6`**
- **No strategy is authorized for DEMO/LIVE promotion.**
