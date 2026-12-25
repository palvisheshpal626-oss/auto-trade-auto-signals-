# Phase 17 — Event-Driven Simulation

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


`IndependentEventSimulator` executes bar-by-bar sequentially with zero shared loop code with `fast_backtester.py`, enforcing:
1. Signal evaluation on closed bar `i` only.
2. Fill at bar `i+1` open (plus configurable `entry_delay_bars`).
3. Conservative SL-before-TP intrabar tie-breaking.
4. Optional gap-through-SL fill at bar open.
5. Optional isolated-margin liquidation check.
