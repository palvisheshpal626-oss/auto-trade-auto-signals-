# Phase 14 — Regression And Runtime
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-quant-lab-v14.0.0` | **Generated:** `2026-12-25T04:58:46.658420+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

- Implemented & verified inside `backend/app/crypto_futures/quant_lab_engine.py` (`cf-quant-lab-v14.0.0`) and `backend/tests/test_phase14_quant_lab.py`.
- Full **36-suite `pytest` regression**: **`153 passed, 152 warnings in 27.55s`** (`exit code 0`).
- New suite: `backend/tests/test_phase14_quant_lab.py` (`4/4` passed).
- Warnings: upstream `hmmlearn` / `statsmodels` / `sklearn` / `pandas` deprecations only.
- Safety locks preserved: sandbox expression allowlist, FDR multiple-testing control, `execution_allowed = false`.
