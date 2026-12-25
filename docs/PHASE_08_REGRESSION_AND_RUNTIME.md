# Phase 08 — Regression & Runtime Verification
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- Full **30-suite `pytest` regression**: **`123 passed, 151 warnings in 37.48s`** (`exit code 0`).
- New Phase 08 suite: `backend/tests/test_phase08_directional_ml.py` (`6/6` passed).
- Warnings: upstream `hmmlearn` / `sklearn` / `pandas` deprecations only.
- Live 5-major H1 Binance USD-M Futures feature extraction: `5/5` valid, `16/16` finite features each.
