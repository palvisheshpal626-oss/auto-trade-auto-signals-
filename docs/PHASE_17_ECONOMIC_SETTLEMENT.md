# Phase 17 — Economic Settlement

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- Live SQLite separation preserved: `cf_signals=1921` (active/resolved), `cf_expired_signal_settlements=190` (kept strictly separate from realized trade P&L).
- No synthetic or expired fills are merged into winning/losing strategy counts.
