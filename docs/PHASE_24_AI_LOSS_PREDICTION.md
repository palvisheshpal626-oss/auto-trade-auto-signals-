# Phase 24 Ai Loss Prediction

**Protection Version:** `cf-capital-protection-v24.0.0` | **Loss Engine:** `cf-loss-prediction-v24.0.0`
**Generated (UTC):** `2026-12-25T11:55:05.155353+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 25:** Not started automatically.


## Chronological Purged DuckDB Experiment (`total=5134`, `train=3593`, `purge=48`, `test=1493`)
Elapsed: **`2.45s`**.

| Model | ROC-AUC | Brier | BSS | Base E[R] | Accepted E[R] | Coverage | Losses Prevented | Wins Missed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| LOGISTIC_REG | 0.4781 | 0.22751 | -0.01252 | 0.0089 | -0.0162 | 60.62% | 381 | 207 |
| HIST_GB | 0.5227 | 0.23119 | -0.02889 | 0.0089 | 0.0456 | 54.59% | 458 | 220 |
| LIGHTGBM | 0.5302 | 0.22694 | -0.01 | 0.0089 | 0.0726 | 58.61% | 423 | 195 |

**Honest Calibration Verdict:** All 3 models produced **`BSS < 0`** (`-0.010` to `-0.029`). Models remain **strictly `RESEARCH_ONLY` / `SHADOW`** — **NOT promoted**!
