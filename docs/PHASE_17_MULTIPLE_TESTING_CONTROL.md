# Phase 17 — Multiple Testing Control

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- Total hypotheses tested: **`70`** (`7 strategies x 5 majors x 2 timeframes`).
- Benjamini-Hochberg FDR significant (`q <= 0.05`): **`0 / 70`**.

Deflated Sharpe penalty (`N=70` trials):

| Strategy | Raw SR/Trade | Noise SR (N=70) | Adj SR | Survives |
| --- | --- | --- | --- | --- |
| CF_TREND_FOLLOWING | -0.0327 | 0.0507 | -0.0834 | False |
| CF_MOMENTUM | -0.0482 | 0.0505 | -0.0987 | False |
| CF_BREAKOUT_RETEST | -0.0106 | 0.0651 | -0.0757 | False |
| CF_MEAN_REVERSION | 0.0153 | 0.2529 | -0.2376 | False |
| CF_VOL_EXPANSION | -0.0179 | 0.1136 | -0.1315 | False |
| CF_PULLBACK_CONTINUATION | -0.0637 | 0.0531 | -0.1168 | False |
| CF_RANGE_TRADING | -0.0854 | 0.0923 | -0.1777 | False |
