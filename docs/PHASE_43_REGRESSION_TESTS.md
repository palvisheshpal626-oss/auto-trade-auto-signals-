# Phase 43 — Regression Tests

**Generated (UTC):** `2026-12-26T04:09:04.404759+00:00`

- New suite: `backend/tests/test_phase43_learning_repair.py` (includes Section 90 synthetic fixtures A–F).
- Scope: Phase 21–43 deterministic suites (`20` suites).
*Result appended after execution.*

- **Command:** `pytest` across all `20` `test_phase(21-43)_*.py` suites
- **Result:** **`67 passed in 2.55s`** (exit code `0`)
- **Includes:** `backend/tests/test_phase43_learning_repair.py` (10/10 tests: safety lock immutability, Section 90 Fixtures A–F, lifecycle transitions, funding & Net R, idempotent backlog + append-only correction preservation, grounded MOTI summary, and 46-report presence check).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
