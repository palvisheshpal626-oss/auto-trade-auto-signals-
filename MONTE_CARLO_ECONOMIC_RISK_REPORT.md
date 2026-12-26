# Monte Carlo Economic Risk Report

10,000-iteration **block-bootstrap Monte Carlo** (`block_size = 5`, `seed = 42`) preserving temporal dependence on the top cumulative OOS candidate: **`ETHUSDT_H1_DONCHIAN_BREAKOUT_20@20bps`** (`n = 170` trades).

| Metric | Measured Value |
|---|---:|
| `p05` end return | `-12.23%` |
| `p50` end return | `+63.28%` |
| `p95` end return | `+230.62%` |
| `p50` max drawdown | `21.96%` |
| `p95` max drawdown | `37.51%` |
| `prob_negative_expectancy` | `0.0713` (`7.13%`) |
| **`prob_dd_ge_10pct`** | **`0.9973` (`99.73%`)** |

**Interpretation:** Even though median net return is positive (`+63.28%`), unscaled full-notional exposure hits `>=10%` drawdown in **`99.73%`** of bootstrapped paths. Strict fractional risk sizing and lower-drawdown entry filtering are mandatory before live capital consideration.
