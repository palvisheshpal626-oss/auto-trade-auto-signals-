# Phase 42 — Regression Tests

**Generated (UTC):** `2026-12-26T03:50:55.420989+00:00`

- New suite: `backend/tests/test_phase42_data_platform.py`.
- Scope: Phase 21–42 deterministic suites (`19` suites).
*Result appended after execution.*

- **Command:** `pytest` across all `19` `test_phase(21-42)_*.py` suites
- **Result:** **`57 passed in 3.86s`** (exit code `0`)
- **Includes:** `backend/tests/test_phase42_data_platform.py` (9/9 tests: safety lock immutability, honest provider registry, `STORAGE_BLOCKED` disk gate, Binance archive URL builder & SHA256 checksum verification, OHLCV validation & causal aggregation, conservative triple-barrier `AMBIGUOUS` handling, independent event clustering & SQLite persistence, grounded MOTI summary, and 42-report presence check).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
