# Phase 17 — Backtest Engine Equivalence

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


Differential verification comparing the new standalone `IndependentEventSimulator` against `fast_backtester.simulate_slice_fast` on `BTCUSDT H1` across all 7 strategies:

- **All exact match:** **`True` (`7/7`)**

| Strategy | Ref Trades | Fast Trades | Dir Diff | Bar Diff | Outcome Diff | Max |dR| | Exact Match |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CF_TREND_FOLLOWING | 559 | 559 | 0 | 0 | 0 | 0.0 | True |
| CF_MOMENTUM | 588 | 588 | 0 | 0 | 0 | 0.0 | True |
| CF_BREAKOUT_RETEST | 363 | 363 | 0 | 0 | 0 | 0.0 | True |
| CF_MEAN_REVERSION | 24 | 24 | 0 | 0 | 0 | 0.0 | True |
| CF_VOL_EXPANSION | 139 | 139 | 0 | 0 | 0 | 0.0 | True |
| CF_PULLBACK_CONTINUATION | 539 | 539 | 0 | 0 | 0 | 0.0 | True |
| CF_RANGE_TRADING | 156 | 156 | 0 | 0 | 0 | 0.0 | True |
