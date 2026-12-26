# Probability Calibration Acceptance

**Generated UTC:** `2026-12-26T06:22:07.690882+00:00`  
**Recovery Commit Baseline:** `f2f91c7` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Overall Acceptance Status:** **`MANUAL_SIGNAL_NOT_READY`** (`NO_VALIDATED_CHAMPION` / `NO_VALIDATED_ECONOMIC_EDGE` / Live signal: **`WAIT`**)

Exploratory `ETHUSDT H1` tree models achieved positive BSS (`CatBoost +0.01208`, `LightGBM +0.01145`, `XGBoost +0.01081`) vs base-rate Brier (`0.24993`). Independent multi-regime & prospective calibration remains pending, so production `calibrated_probability` stays **`null`**.
