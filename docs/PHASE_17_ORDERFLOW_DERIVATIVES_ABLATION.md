# Phase 17 — Orderflow & Derivatives Ablation

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- DuckDB funding history inspected: **`17,316`** rows, mean rate **`-1.68e-06`**, min **`-0.02`**, max **`0.0042995`**.
- OI history: **`12,628`** rows; liquidations: **`4,277`** rows.
- Orderflow/derivatives live streaming remains incomplete for historical backtests beyond the stored snapshots.
