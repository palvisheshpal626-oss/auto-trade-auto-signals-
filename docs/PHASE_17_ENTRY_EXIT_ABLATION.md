# Phase 17 — Entry & Exit Ablation

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- Prior Phase 09 entry analysis (`n=4,002`): `45.85%` raw breakouts structurally failed within 3 bars; `C_plus_anti_chase` cut DD `-72.7%`.
- Prior Phase 10 exit analysis (`n=4,003`): `ATR_2.5x` reduced fee drag (`-0.0170R`, `DD 136.95R`); `PARTIAL_50_50_BE` best dynamic (`-0.0658R`).
- Phase 17 validates baseline exits under 1-bar delay and gap-through-SL stress (see `PHASE_17_EXECUTION_STRESS.md`).
