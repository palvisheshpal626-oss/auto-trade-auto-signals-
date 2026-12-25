# Phase 20.2.1 — ML & River Delayed-Feedback Leakage Repair
**Run ID:** `p2021-20261223151229` | **Samples:** `13,111` | **Features:** `16` causal | **Baseline Holdout Exp:** `-0.0404R` | **Brier:** `0.2166`

## 1. River Leakage Repair Verified (`DelayedFeedbackRiverQueue`)
- **Invalidated Phase 20.2 leaky AUC:** `0.6468*` (`INVALID`)
- **Corrected leak-free AUC:** **`0.5351`** (`13,111 / 13,111` future labels blocked until `exit_ts_ms <= entry_ts_ms`!)
- **Corrected Brier / BSS:** `0.2336` / `-0.0783`
- **Accept (`prob >= 0.40`):** `539` trades, `34.88%` WR, **`+0.1158R` (`Δ +0.1562R` vs baseline!)**
- Unit test verified: [test_phase20_2_1_leak_fix.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_phase20_2_1_leak_fix.py) (`1 passed in 1.90s`).

## 2. Expanded 16-Feature Batch Models & Strict OOF Stacking Ensemble
| Model | ROC-AUC | PR-AUC | Brier | BSS | Accept n | Accept WR% | Accept Exp R |
|---|---:|---:|---:|---:|---:|---:|---:|
| `MODEL_A_LOGISTIC_16F` | `0.4989` | `0.3077` | `0.2181` | `-0.0069` | `34` | `20.59%` | `-0.3996R` |
| `MODEL_B_RF_16F` | `0.5196` | `0.3279` | `0.2170` | `-0.0016` | `73` | `27.40%` | `-0.1839R` |
| `MODEL_C_HIST_GB_16F` | **`0.5238`** | **`0.3368`** | `0.2182` | `-0.0070` | `173` | `34.10%` | **`+0.0635R`** |
| **`MODEL_D_LIGHTGBM_16F`** | `0.5162` | `0.3314` | `0.2186` | `-0.0091` | **`209`** | **`37.80%`** | **`+0.1961R`** |
| `MODEL_E_XGBOOST_16F` | `0.5186` | `0.3282` | `0.2179` | `-0.0059` | `118` | `30.51%` | `-0.0478R` |
| `ENSEMBLE_STACKING_OOF_16F` | `0.4814` | `0.3154` | `0.2183` | `-0.0077` | `0` | `0.00%` | `REJECTED` |

`auto_promotion_applied = false` (all batch models remain `BSS < 0`).
