# Phase 10 — Position Sizing And Margin
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-intelligent-exit-v10.0.0` | **Generated:** `2026-12-25T04:40:37.884231+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

- Implemented & verified inside `backend/app/crypto_futures/intelligent_exit_engine.py` (`cf-intelligent-exit-v10.0.0`), `phase10_exit_research.py`, and `backend/tests/test_phase10_intelligent_exit.py`.
- Safety locks preserved: no active stop widening, `min_reward_risk = 1.80`, `LIQUIDATION_CHECK_UNAVAILABLE` fails closed, `execution_allowed = false`.
