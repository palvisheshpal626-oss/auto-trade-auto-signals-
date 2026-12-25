# Phase 08 — Neural Model Research Status
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- Deferred intentionally: tabular baselines (`LOGISTIC_REG`, `RF`, `HIST_GB`, `LightGBM`, `XGBoost`) show near-noise signal (`ROC-AUC 0.51–0.54`) on OHLCV-only features; deploying deep learning before richer causal orderflow/microstructure data accumulates would overfit.
