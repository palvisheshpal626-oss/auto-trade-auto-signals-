# Phase 17 — Portfolio Backtest

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- Prior Phase 13 portfolio risk audit (`14,998` aligned H1 bars): `BTC<->ETH corr = 0.8468`, `4/5` majors in Cluster 1 (`BNB` Cluster 2), Ledoit-Wolf `PSD=True`, `ES95=1.4067%`, `ES99=2.4101%`, `$10k` LONG `-10% BTC` stress = `-$1,095.44`.
- Pooled Phase 17 equity curve shows severe correlated drawdown (`800.63R`) when all 7 strategies trade simultaneously without portfolio caps.
