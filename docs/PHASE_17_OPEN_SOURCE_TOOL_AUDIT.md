# Phase 17 — Open-Source Tool Audit

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


## Verified Python Runtimes
- Production `.venv`: Python `3.13.17` (`numpy 2.5.5`, `pandas 3.1.2`, `scipy 1.18.1`, `statsmodels 0.15.0`, `arch 9.0.0`, `sklearn 1.10.0`, `lightgbm 4.7.0`, `xgboost 3.4.1`, `river 0.27.0`, `optuna 5.1.0`, `mlflow 3.18.1`, `shap 0.54.1`, `duckdb 2.0.1`, `talib 0.8.4`, `hmmlearn 0.3.3`, `vectorbt 1.2.2`).
- Isolated `research_envs/fincept`: Python `3.11.17` (`catboost 1.2.10`, `ruptures 1.1.10`, `cvxpy 1.10.0`).
- Not installed in either runtime: `qlib`, `rdagent`, `nautilus_trader`, `pysr`, `deap`, `tsfresh`.
- Phase 17 independent simulator uses pure Python + NumPy so it has zero hidden loop coupling with `vectorbt` or `fast_backtester`.
