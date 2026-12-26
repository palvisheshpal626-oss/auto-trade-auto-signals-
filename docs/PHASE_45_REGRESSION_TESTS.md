# Phase 45 — Regression Tests

**Generated (UTC):** `2026-12-26T04:13:57.652838+00:00`

- New suite: `backend/tests/test_phase45_strategy_forensics.py` (includes Section 99 Fixtures A–F).
- Scope: Phase 21–45 deterministic suites (`22` suites).
*Result appended after execution.*

- **Command:** `pytest` across all `22` `test_phase(21-45)_*.py` suites
- **Result:** **`82 passed in 2.80s`** (exit code `0`)
- **Includes:** `backend/tests/test_phase45_strategy_forensics.py` (8/8 tests: safety lock immutability, Section 99 Fixtures A–F, equal-risk qty recalculation, cost-stress ordering, Cohen's d, grounded MOTI summary, and 53-report presence check).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
