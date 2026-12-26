# Phase 51 — Regression Tests

**Generated (UTC):** `2026-12-26T04:48:58.416832+00:00`

- New suite: `backend/tests/test_phase51_calibration_ev.py` (includes Section 96 Fixtures A–E & Section 97 Fixtures A–H).
- Scope: Phase 21–51 deterministic suites (`28` suites).
*Result appended after execution.*

- **Command:** `pytest` across all `28` `test_phase(21-51)_*.py` suites
- **Result:** **`139 passed in 3.28s`** (exit code `0`)
- **Includes:** `backend/tests/test_phase51_calibration_ev.py` (7/7 tests: safety lock immutability, Section 96 Fixtures A–E, Section 97 Fixtures A–H, grounded MOTI summary, and 53-report presence check).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
