# Phase 17 — Reproducibility & MLflow

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- Deterministic seeds locked: `block_bootstrap seed=42`, `synthetic_shock seed=17`.
- Every dataset has a recorded SHA-256 hash in `PHASE_17_DATASET_INSPECTION_LEDGER.md`.
- `mlflow 3.18.1` is installed in `.venv` for experiment tracking; Phase 17 writes canonical JSON artifacts to `scratch/phase17_validation_research.json`.
