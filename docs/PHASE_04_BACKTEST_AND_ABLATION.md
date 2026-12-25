# PHASE 04 — BACKTEST AND ABLATION

Matched DuckDB ablation (`BTC/ETH/SOL/BNB/XRP` H1 entries, **`9,723 / 9,723` verified zero-leakage `as_of` joins**):

| Variant | `n` | W / L / Flat | WR | Exp R (`1x`) | PF (`1x`) | Total R (`1x`) | Max DD (`1x`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `A_single_tf_H1_baseline` | 9,723 | 2,983 / 6,702 / 38 | 30.80% | `-0.0901R` | 0.882 | `-876.33R` | 905.81R |
| `C_H1_plus_D1_trend` | 5,071 | 1,575 / 3,480 / 16 | 31.16% | `-0.0644R` | 0.915 | `-326.65R` | 371.26R |
| `B_H1_plus_H4_trend` | 5,673 | 1,778 / 3,874 / 21 | **31.46%** | `-0.0427R` | 0.944 | `-242.50R` | 335.23R |
| **`D_H1_plus_H4_and_D1_aligned`** | 3,627 | 1,134 / 2,481 / 12 | 31.37% | **`-0.0362R`** | **0.952** | **`-131.34R`** | **`187.66R`** |

**Measured Gain:** Requiring both `H4` and `D1` closed-candle trend alignment improved expectancy by **`+0.0539R`** and cut max drawdown by **`-79.3%`** (`905.81R → 187.66R`).
