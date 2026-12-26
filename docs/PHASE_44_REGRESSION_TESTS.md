# Phase 44 — Regression Tests

**Generated (UTC):** `2026-12-26T04:11:22.497209+00:00`

- New suite: `backend/tests/test_phase44_scanner_engine.py`.
- Scope: Phase 21–44 deterministic suites (`21` suites).
*Result appended after execution.*

- **Command:** `pytest` across all `21` `test_phase(21-44)_*.py` suites
- **Result:** **`74 passed in 2.56s`** (exit code `0`)
- **Includes:** `backend/tests/test_phase44_scanner_engine.py` (7/7 tests: safety lock immutability, dual-drive non-destructive storage check, dynamic contract eligibility filter, market breadth math, incremental EMA/RSI/ATR accuracy, direction-preserving signal contract + conflict resolver, grounded MOTI summary, and 49-report presence check).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
