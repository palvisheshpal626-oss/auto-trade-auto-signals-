# Calibration Method Comparison

Real purged chronological benchmark (`ETHUSDT` `H1`, `24h` horizon, `20 bps` RT cost, `eval_n = 3,716`, `temperature_opt = 0.4039`):

| Method | Brier | BSS vs Base | Log Loss | ECE (10-bin) | MCE (10-bin) | ROC-AUC | Slope | Classification |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `BASE_RATE_CONSTANT` | `0.24833` | `0.00000` | `0.68981` | `0.02846` | `0.02846` | `0.5000` | `0.0000` | Baseline |
| `RAW_SCORE` | `0.24974` | `-0.00569` | `0.69265` | `0.03874` | `0.60291` | `0.4929` | `-0.3086` | `CALIBRATION_FAILED` |
| `PLATT_SIGMOID` | `0.25399` | `-0.02279` | `0.70198` | `0.07047` | `0.39127` | `0.4929` | `-0.1083` | `CALIBRATION_FAILED` |
| `ISOTONIC_REGRESSION` | `0.25902` | `-0.04306` | `0.76932` | `0.07069` | `0.56086` | `0.4938` | `-0.0150` | `CALIBRATION_FAILED` |
| `TEMPERATURE_SCALING` | `0.25237` | `-0.01627` | `0.69855` | `0.06025` | `0.41191` | `0.4929` | `-0.1237` | `CALIBRATION_FAILED` |
| `BETA_CALIBRATION` | `0.25403` | `-0.02297` | `0.70207` | `0.07062` | `0.37339` | `0.4929` | `-0.1081` | `CALIBRATION_FAILED` |

**Result:** Every calibrator produced **negative Brier skill** and **negative slope** vs base rate. Zero calibrators pass acceptance.
