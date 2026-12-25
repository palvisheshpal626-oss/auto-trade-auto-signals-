# Phase 11 — Stacking And Oof Validation
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-ensemble-meta-v11.0.0` | **Generated:** `2026-12-25T04:44:41.139471+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

- Implemented & verified inside `backend/app/crypto_futures/ensemble_meta_engine.py` (`cf-ensemble-meta-v11.0.0`), `phase11_ensemble_research.py`, and `backend/tests/test_phase11_ensemble_meta.py`.
- Safety locks preserved: semantic probability matching, unavailable specialists excluded, hard gates always win, `execution_allowed = false`.
