# Personal Capital Economic Validation

Exact `Decimal` eligibility matrix at **`1%` max risk**, `1×` leverage (`ETHUSDT`: `entry=1558.97`, `sl=1528.8784`, `step=0.001`, `min_notional=20.0`; `BTCUSDT`: `entry=48975.5`, `sl=48000.0`, `step=0.001`, `min_notional=50.0`):

| Capital (USDT) | 1% Risk Budget | ETH Qty | ETH Notional | ETH Decision | BTC Qty | BTC Notional | BTC Decision |
|---:|---:|---:|---:|---|---:|---:|---|
| `10` | `0.10` | `0.003` | `4.68` | `WAIT_BELOW_MIN_NOTIONAL` | `0.000` | `0.00` | `WAIT_BELOW_MIN_NOTIONAL` |
| `25` | `0.25` | `0.007` | `10.91` | `WAIT_BELOW_MIN_NOTIONAL` | `0.000` | `0.00` | `WAIT_BELOW_MIN_NOTIONAL` |
| `50` | `0.50` | `0.015` | `23.38` | `ELIGIBLE` | `0.000` | `0.00` | `WAIT_BELOW_MIN_NOTIONAL` |
| `100` | `1.00` | `0.031` | `48.33` | `ELIGIBLE` | `0.000` | `0.00` | `WAIT_BELOW_MIN_NOTIONAL` |
| `250` | `2.50` | `0.077` | `120.04` | `ELIGIBLE` | `0.002` | `97.95` | `ELIGIBLE` |
| `500` | `5.00` | `0.155` | `241.64` | `ELIGIBLE` | `0.004` | `195.90` | `ELIGIBLE` |
| `1,000` | `10.00` | `0.311` | `484.84` | `ELIGIBLE` | `0.009` | `440.78` | `ELIGIBLE` |
| `2,500` | `25.00` | `0.778` | `1212.88` | `ELIGIBLE` | `0.024` | `1175.41` | `ELIGIBLE` |
| `5,000` | `50.00` | `1.556` | `2425.76` | `ELIGIBLE` | `0.048` | `2350.82` | `ELIGIBLE` |
| `10,000` | `100.00` | `3.113` | `4853.07` | `ELIGIBLE` | `0.096` | `4701.65` | `ELIGIBLE` |

Small accounts (`10–25 USDT` for ETH; `10–100 USDT` for BTC) are strictly returned as `WAIT_BELOW_MIN_NOTIONAL` rather than increasing leverage or risk.
