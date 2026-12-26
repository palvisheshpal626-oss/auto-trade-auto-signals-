# Phase 50 — Regression Tests

**Generated (UTC):** `2026-12-26T04:36:22.486232+00:00`

- New suite: `backend/tests/test_phase50_entry_exit.py` (includes Section 106 Fixtures A–K).
- Scope: Phase 21–50 deterministic suites (`27` suites).
*Result appended after execution.*

- **Command:** `pytest` across all `27` `test_phase(21-50)_*.py` suites
- **Result:** **`132 passed in 13.48s`** (exit code `0`)
- **Includes:** `backend/tests/test_phase50_entry_exit.py` (12/12 tests: safety lock immutability, Section 106 Fixtures A–K, monotonic trailing stop, grounded MOTI summary, and 51-report presence check).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
