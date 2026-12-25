# Phase 29 Regression Tests

**Engine Version:** `cf-strategy-tournament-v29.0.0`
**Tournament Run ID:** `trn-d1ba66cba7` | **Generated (UTC):** `2026-12-25T12:18:07.299840+00:00`
**Candidates Evaluated:** **`14`** | **Eligible Cost-Robust Challengers:** **`0`**
**Best Holding Horizon (Relative):** **`24h`** | **Elapsed:** **`14.01s`**
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **50/60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 30:** Not started automatically.


## Regression Suites
- New deterministic suite: `backend/tests/test_phase29_strategy_tournament.py` (2 comprehensive test groups covering adaptive holding periods, directional conflict resolution, suspension reactivation governance, SHA-256 config hashing, tournament ranking, SQLite persistence, and grounded MOTI summary).
- Full 54-suite `pytest` regression: **`206 passed, 0 failed, 226 warnings in 78.74s`** (exit code `0`).
