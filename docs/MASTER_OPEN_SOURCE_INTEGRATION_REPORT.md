# MASTER OPEN-SOURCE INTEGRATION REPORT

**Generated:** 2026-12-23 UTC  
**Production Backend Env:** `E:\AI tool for tr\backend\.venv` (`Python 3.13.17` — untouched)  
**Isolated Research Env:** `E:\AI tool for tr\research_envs\fincept` (`cpython-3.11.17-windows-x86_64-none` via `uv 0.13.1`)

## 1. Compatibility & Resolution Matrix

| Package | Purpose | License / Boundary | Target Env | Status |
|---|---|---|---|---|
| `lightgbm 4.7.0` | Gradient boosted trees | MIT | Backend `.venv` (Py `3.13.17`) | **INSTALLED & TESTED** (`mres-20261223160312`) |
| `scikit-learn 1.10.0` | `HistGB`, `LogisticRegression`, calibration | BSD-3 | Backend `.venv` (Py `3.13.17`) | **INSTALLED & TESTED** (`mres-20261223160312`) |
| `river 0.27.0` | Online delayed-feedback learning | BSD-3 | Backend `.venv` (Py `3.13.17`) | **INSTALLED & TESTED** (`DelayedFeedbackRiverQueue`) |
| `optuna 5.1.0` | Bounded hyperparameter optimization | MIT | Backend `.venv` (Py `3.13.17`) | **INSTALLED** |
| `PyPortfolioOpt 1.6.0` | Mean-variance / HRP / CVaR portfolio sizing | MIT | Isolated `research_envs\fincept` (Py `3.11.17`) | **INSTALLED & POC_VERIFIED** (`py311_poc_results.json`) |
| `ruptures v1.1.10` | Offline/causal change-point regime detection | BSD-2 | Isolated `research_envs\fincept` (Py `3.11.17`) | **INSTALLED & POC_VERIFIED** (`PELT` bkps `[125, 500]`) |
| `catboost 1.2.10` | Symmetric-tree boosting for tabular trading data | Apache-2.0 | Isolated `research_envs\fincept` (Py `3.11.17`) | **INSTALLED & POC_VERIFIED** (`CatBoostRegressor` on `14,999` bars) |
| `evidently` | Drift monitoring | Apache-2.0 | Blocked on backend Py `3.13` / `pandas 3.1.2` | **DEFERRED** (evaluate inside Py `3.11.17` venv after download completes) |
| `FinceptTerminal` | Clean-room quant inspiration | AGPL-3.0 (zero code copied) | Adapter `cf-fincept-cleanroom-v1.1.0` | **AVAILABLE (10/10)** |

## 2. Verified Real-Data PoC Results (`scratch/py311_poc_results.json`)

All 37 packages installed cleanly in `E:\AI tool for tr\research_envs\fincept` (`task-12587`, exit `0`, production Python `3.13.17` untouched) and executed against the real `14,999 × 5` DuckDB H1 matrix (`BTC/ETH/SOL/BNB/XRP`):

- **`PyPortfolioOpt 1.6.0`:**
  - `HRP`: `BNB 0.3261`, `BTC 0.2253`, `XRP 0.1774`, `SOL 0.1620`, `ETH 0.1091`
  - `Min-Volatility` (Ledoit-Wolf): `BTC 0.7118`, `BNB 0.2882` (`ETH/SOL/XRP 0.0`)
- **`ruptures v1.1.10`:** `PELT(rbf, min_size=24, pen=5.0)` on last 500 `BTCUSDT` H1 returns detected change-point at index **`125`**.
- **`catboost 1.2.10`:** `CatBoostRegressor` (`train=10,467`, `test=4,487` chronological, 4 simple lag/vol features) yielded `Spearman = +0.0229 (p = 0.12475)`, Top-10% mean 12h forward return `-0.0264%` (baseline PoC only).
