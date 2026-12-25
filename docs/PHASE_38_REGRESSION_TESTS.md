# Phase 38 Regression Tests

**Engine Version:** `cf-reliability-v38.0.0`
**Generated (UTC):** `2026-12-25T13:38:04.671333+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Phase 38 Status:** **`TECHNICAL_IMPLEMENTATION_COMPLETE`** | **Soak:** **`LONG_DURATION_TEST_INCOMPLETE`** | **Phase 39 Readiness:** **`NOT_READY_FOR_PHASE_39`**


New deterministic suite: `backend/tests/test_phase38_reliability.py` (`2 passed in 0.37s`: liveness/readiness/stale/blocked transitions, frozen-worker & missing-heartbeat detection, exponential backoff circuit breaker, disk pressure thresholds, isolated SQLite online backup & restore with SHA-256, incident persistence, and MOTI summary).

Combined Phase 21–38 deterministic regression (15 suites): **`39 passed, 0 failed in 2.55s`** (exit code `0`). Full repository M01–M24 + Phase 01–35 suite was verified at **`367 passed, 1 external net timeout`** in Phase 35.
