# Phase 37 Regression Tests

**Engine Version:** `cf-moti-assistant-v37.0.0`
**Generated (UTC):** `2026-12-25T13:30:28.685647+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Physical Wake-Word:** **`PENDING_OPERATOR_TEST`** | **Physical Speaker:** **`PENDING_OPERATOR_CONFIRMATION`**
**Final Verdict:** **`TECHNICAL_PASS_PHYSICAL_PENDING`** | **Phase 38:** Not started automatically.


New deterministic suite: `backend/tests/test_phase37_moti_assistant.py` (`2 passed in 0.69s`: greeting deduplication, symbol/timeframe/capital extraction, prompt-injection & execution blocker, follow-up context resolution, infeasible capital check, SQLite turn persistence).

Combined Phase 21–37 deterministic regression (14 suites): **`37 passed, 0 failed in 2.48s`** (exit code `0`). Full repository M01–M24 + Phase 01–35 suite was verified at **`367 passed, 1 external net timeout`** in Phase 35.
