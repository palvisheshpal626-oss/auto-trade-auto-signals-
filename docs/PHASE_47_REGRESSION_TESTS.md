# Phase 47 — Regression Tests

**Generated (UTC):** `2026-12-26T04:19:23.698192+00:00`

- New suite: `backend/tests/test_phase47_alpha_engine.py` (includes Section 110 Fixtures A–H).
- Scope: Phase 21–47 deterministic suites (`24` suites).
*Result appended after execution.*

- **Command:** `pytest` across all `24` `test_phase(21-47)_*.py` suites
- **Result:** **`99 passed in 2.57s`** (exit code `0`)
- **Includes:** `backend/tests/test_phase47_alpha_engine.py` (11/11 tests: safety lock immutability, Section 110 Fixtures A–H, Rank IC, redundancy detection, grounded MOTI summary, and 64-report presence check).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
