# Final Probability Calibration Acceptance

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Overall Classification:** **`CALIBRATED_PROBABILITY_UNAVAILABLE`** | **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**
- **Safety Lock:** `shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false`.

## Final Model & Calibrator Classifications

| Model / Calibrator | Classification |
|---|---|
| `shadow_v1` `C01` (`catboost_eth_h1.cbm`) | `PROSPECTIVE_CALIBRATION_PENDING` |
| `shadow_v1` `C02` (`lgbm_eth_h1.joblib`) | `PROSPECTIVE_CALIBRATION_PENDING` |
| `shadow_v1` `C05` (`xgb_eth_h1.joblib`) | `PROSPECTIVE_CALIBRATION_PENDING` |
| `shadow_v1` `C06` (`logreg_eth_h1.joblib`) | `PROSPECTIVE_CALIBRATION_PENDING` |
| `PLATT_SIGMOID` (baseline ETH H1 `24h`) | `CALIBRATION_FAILED` (`BSS = -0.02279`) |
| `ISOTONIC_REGRESSION` (baseline ETH H1 `24h`) | `CALIBRATION_FAILED` (`BSS = -0.04306`) |
| `TEMPERATURE_SCALING` (baseline ETH H1 `24h`) | `CALIBRATION_FAILED` (`BSS = -0.01627`) |
| `BETA_CALIBRATION` (baseline ETH H1 `24h`) | `CALIBRATION_FAILED` (`BSS = -0.02297`) |
| Manual real-account signal qualification | **`WAIT — MANUAL_SIGNAL_NOT_READY`** |
