# Phase 39 Regression Tests

**Engine Version:** `cf-demo-campaign-v39.0.0`
**Generated (UTC):** `2026-12-25T13:41:40.003374+00:00`
**Config Hash:** `a685edbea8526179dfd701d6d0adee3b46c95c95f360fbb19e8e11a8e96321a8`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Campaign Status:** **`DEMO_AUTHORIZATION_REQUIRED`** | **Technical Pilot:** **`PILOT_AUTHORIZATION_REQUIRED`** | **Next Phase:** **`NOT_READY_FOR_PHASE_40`**


New deterministic suite: `backend/tests/test_phase39_demo_campaign.py` (`2 passed in 0.40s`: authorization checks, LIVE rejection, expiration enforcement, fail-closed preflight, small-account feasibility matrix, technical-pilot vs strategy order tagging, config hash determinism, and MOTI summary).

Combined Phase 21–39 deterministic regression (16 suites): **`41 passed, 0 failed in 2.46s`** (exit code `0`). Full repository M01–M24 + Phase 01–35 suite was verified at **`367 passed, 1 external net timeout`** in Phase 35.
