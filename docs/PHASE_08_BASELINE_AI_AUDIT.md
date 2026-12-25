# Phase 08 — Baseline AI Forensic Audit
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


- Branch: `fix/cf-signal-clarity-and-performance` (post-Phase 07 commit `c30e0b1`).
- Installed `.venv` ML stack verified: `lightgbm 4.7.0`, `xgboost 3.4.1`, `sklearn 1.10.0`, `river 0.27.0`, `optuna 5.1.0`, `mlflow 3.18.1`, `shap 0.54.1`.
- SQLite ML state: `cf_phase20_2_ml = 1`, `cf_river_feedback_queue = 0`, `cf_learning_events = 1`, `cf_loss_reflexions = 69`.
- **Major forensic defect caught during Phase 08:** naive prequential `RIVER_ONLINE` (`learn_one` immediately after prediction) leaked overlapping 36-bar labels, creating a fake `ROC-AUC 0.6073 / +0.2832R`. Corrected with strict delayed feedback (`+36h`), collapsing to `ROC-AUC 0.5535 / BSS -0.0227 / -0.0070R`.
