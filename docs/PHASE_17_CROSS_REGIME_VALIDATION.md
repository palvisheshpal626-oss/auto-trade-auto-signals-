# Phase 17 — Cross-Regime Validation

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


Prior Phase 06 DuckDB regime analysis (`regime_intelligence.py`, `cf-causal-regime-v6.0.0`) established:
- `EXTREME_VOLATILITY_EXPANSION`: `n=230`, **`+0.1234R`**, `PF 1.202`, `DD 15.72R`
- Directional `TREND_UP` / `TREND_DOWN` regimes were negative after costs.
- Regime hysteresis reduced state flips `53 -> 15` (`-71.7%`).
