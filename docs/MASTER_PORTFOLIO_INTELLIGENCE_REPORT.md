# MASTER PORTFOLIO INTELLIGENCE REPORT

**Generated:** 2026-12-23 UTC  
**PyPortfolioOpt Version:** `1.6.0` (isolated Python `3.11.17` via `Py311QuantBridge` v`1.0.0`)

## 1. Trailing-Data HRP & Ledoit-Wolf Allocation (`499` Real H1 Bars)

| Asset | HRP Weight | Ledoit-Wolf MinVol | HRP Risk Contribution |
|---|---:|---:|---:|
| `BNBUSDT` | `15.55%` | `51.35%` | `14.34%` |
| `BTCUSDT` | `12.03%` | `0.00%` | `12.32%` |
| `ETHUSDT` | `21.67%` | `0.00%` | `23.26%` |
| `SOLUSDT` | `21.77%` | `0.00%` | `23.30%` |
| `XRPUSDT` | `28.97%` | `48.65%` | `26.78%` |

*(Estimated annualized basket volatility: `78.83%`. These trailing-data weights must be adapted for leveraged perpetual margin, funding, and liquidation risk before any execution sizing.)*

## 2. Concurrency Cap Simulation (`n=190` Real Settled Live Signals)

Unconstrained historical replay reached **`144` max concurrent open positions** across `140` 1h `(symbol, hour)` clusters.

| Cap | `n` | W / L / Flat | WR | Expectancy | PF | Total net R | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `max_3` | 6 | 2 / 4 / 0 | 33.33% | `-0.0206R` | 0.952 | `-0.12R` | `1.56R` |
| `max_5` | 10 | 4 / 5 / 1 | 40.00% | `-0.0159R` | 0.958 | `-0.16R` | `2.76R` |
| `max_10` | 17 | 8 / 8 / 1 | 47.06% | `+0.0210R` | 1.058 | `+0.36R` | `3.81R` |
| `max_20` | 30 | 14 / 15 / 1 | 46.67% | `+0.0362R` | 1.101 | `+1.09R` | `6.77R` |
| `max_50` | 70 | 29 / 39 / 2 | 41.43% | `-0.0559R` | 0.873 | `-3.92R` | `14.29R` |
| `unlimited` | 190 | 72 / 113 / 5 | 37.89% | `-0.1554R` | 0.708 | `-29.53R` | `38.41R` |

> Sample sizes for `max_10` (`n=17`) and `max_20` (`n=30`) are insufficient for promotion. Keep concurrency controls strictly in `SHADOW` evaluation.
