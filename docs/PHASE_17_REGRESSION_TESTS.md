# Phase 17 — Regression Tests

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- New deterministic suite: `backend/tests/test_phase17_independent_validator.py` (`4` comprehensive unit tests covering safety lock, SHA-256 inspection ledger, purged walk-forward non-overlap, differential equivalence vs `fast_backtester`, conservative SL-before-TP tie-break, block-bootstrap Monte Carlo, losing-streak stress, synthetic shock, BH-FDR, deflated Sharpe penalty, and challenger classification).
- Crypto-Futures & Phase 01–17 focused run (`21` suites): **`98/98 passed`**.
- Full expanded regression (`43` suites): **`175 passed, 0 failed, 234 warnings in 111.30s`** (exit code `0`).
