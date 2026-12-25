# Phase 14 — Regime And Timeframe Research
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-quant-lab-v14.0.0` | **Generated:** `2026-12-25T04:58:46.658420+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

- Implemented & verified inside `backend/app/crypto_futures/quant_lab_engine.py` (`cf-quant-lab-v14.0.0`) and `backend/tests/test_phase14_quant_lab.py`.
- Safety locks preserved: sandbox expression allowlist, FDR multiple-testing control, `execution_allowed = false`.
