# High-Confidence Signal Validation

Frozen `PLATT_SIGMOID` evaluation bands (`ETHUSDT H1`, `24h` horizon, `20 bps` RT cost, `eval_n = 3,716`):

| Band | `n` | Mean Pred Prob | Observed Win Rate | Mean Net (bps) | Status |
|---|---:|---:|---:|---:|---|
| `<50%` | `2,426` | `0.4380` | `0.4472` | `-25.62` | Negative expectancy |
| `50-60%` | `1,212` | `0.5296` | `0.4497` | `-32.40` | Overconfident & negative |
| `60-70%` | `68` | `0.6232` | `0.5000` | `-36.37` | Overconfident & negative |
| `70-80%` | `10` | `0.7301` | `0.9000` | `+33.43` | **`INSUFFICIENT_CALIBRATION_DATA` (`n=10`)** |
| `>=80%` | `0` | — | — | — | No observations |

No frozen confidence band qualifies for manual signal certification.
