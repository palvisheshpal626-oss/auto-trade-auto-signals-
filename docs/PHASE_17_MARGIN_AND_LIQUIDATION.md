# Phase 17 — Margin & Liquidation

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- Isolated leverage stress at **`10.0x`** with **`0.5%`** maintenance margin rate proxy on `BTCUSDT` + `ETHUSDT`:
- Liquidations triggered: **`0`** across all 7 strategies because configured ATR stop-losses sit well inside the ~`9.5%` liquidation distance.
- Note: extreme gap events outside the simulated stop remain captured by the gap-through-SL and synthetic shock stress tests.
