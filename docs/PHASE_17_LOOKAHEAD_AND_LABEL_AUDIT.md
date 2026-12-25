# Phase 17 — Lookahead & Label Audit

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- Closed bar `i` evaluates features using strictly `0..i` (zero centered windows, zero future leakage).
- Entry executes at bar `i+1` open (`entry_delay_bars=0`) or `i+2` open (`entry_delay_bars=1`).
- Ambiguous intrabar SL/TP collisions resolve conservatively to **SL first**.
- Phase 08 previously caught and repaired naive River online overlap leakage (strict `+36h` delayed queue enforced).
