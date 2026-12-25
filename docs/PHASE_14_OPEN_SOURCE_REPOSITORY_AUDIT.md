# Phase 14 — Open-Source Runtime Audit
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-quant-lab-v14.0.0` | **Generated:** `2026-12-25T04:58:46.658420+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

- **Python `3.13.17` (`.venv`):** `numpy 2.5.5`, `pandas 3.1.2`, `scipy 1.18.1`, `statsmodels 0.15.0`, `arch 9.0.0`, `sklearn 1.10.0`, `lightgbm 4.7.0`, `xgboost 3.4.1`, `river 0.27.0`, `optuna 5.1.0`, `mlflow 3.18.1`, `shap 0.54.1`, `duckdb 2.0.1`, `talib 0.8.4`, `hmmlearn 0.3.3`, `vectorbt 1.2.2`.
- **Python `3.11.17` (`research_envs/fincept`):** `catboost 1.2.10`, `ruptures v1.1.10`, `cvxpy 1.10.0`.
- **Missing / Blocked Dependencies:** `qlib` (`QLIB_INTEGRATION_PENDING`), `rdagent` (`RD_AGENT_INTEGRATION_PENDING`), `nautilus_trader`, `pysr`, `deap`, `tsfresh`.
