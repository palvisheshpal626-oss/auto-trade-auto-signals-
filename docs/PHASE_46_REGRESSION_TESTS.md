# Phase 46 — Regression Tests

**Generated (UTC):** `2026-12-26T04:17:04.950015+00:00`

- New suite: `backend/tests/test_phase46_regime_adaptive.py`.
- Scope: Phase 21–46 deterministic suites (`23` suites).
*Result appended after execution.*

- **Command:** `pytest` across all `23` `test_phase(21-46)_*.py` suites
- **Result:** **`88 passed in 2.56s`** (exit code `0`)
- **Includes:** `backend/tests/test_phase46_regime_adaptive.py` (6/6 tests: safety lock immutability, multi-dimensional causal regime classifier, hysteresis + emergency override, instrument profiler + small-sample protection, strict `WAIT` adaptive strategy selector, grounded MOTI summary, and 55-report presence check).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
