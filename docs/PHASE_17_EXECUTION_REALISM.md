# Phase 17 — Execution Realism

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


Stress comparison on `BTCUSDT` + `ETHUSDT` (H1/H4) across 1-bar entry delay, gap-through-SL fills, `+5 bps` extra spread, and `10x` isolated liquidation checks:

| Strategy | 1-Bar Delay E[R] | Gap-Through-SL E[R] | +5 bps Spread E[R] | 10x Liqs |
| --- | --- | --- | --- | --- |
| CF_TREND_FOLLOWING | -0.0746 | -0.0994 | -0.1389 | 5 |
| CF_MOMENTUM | -0.1093 | -0.1073 | -0.1489 | 2 |
| CF_BREAKOUT_RETEST | -0.0794 | -0.0749 | -0.1151 | 3 |
| CF_MEAN_REVERSION | -0.1996 | -0.0369 | -0.0806 | 0 |
| CF_VOL_EXPANSION | -0.0949 | 0.021 | -0.0171 | 2 |
| CF_PULLBACK_CONTINUATION | -0.0748 | -0.1207 | -0.1623 | 1 |
| CF_RANGE_TRADING | -0.1847 | -0.2222 | -0.2665 | 0 |
