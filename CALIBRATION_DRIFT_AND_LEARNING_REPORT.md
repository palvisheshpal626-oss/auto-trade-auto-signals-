# Calibration Drift & Learning Report

- Observed chronological base-rate drift: `train_base_rate = 0.4787` → `eval_base_rate = 0.4502` (`-2.85` percentage points).
- Observed raw score miscalibration: `cal_intercept = -0.2199`, `cal_slope = -0.3086`.
- Live M21 learning events (`p35_learning_events`): `190` preserved; `0` new settlements ingested from `C01`–`C06` yet (`PENDING_MATURITY`).
- Rule enforced: drift does **NOT** trigger automatic retraining or promotion.
