# PHASE 03 — QUANTITATIVE ABLATION

Matched ablation on `5` symbols × `H1`+`H4` (`15 bps` `1.0x` cost, `SL=1.5 ATR`, `TP=2.0R`, `max_hold=36`):

| Variant | `n` | W / L / Flat | WR | Expectancy R | PF | Total R | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `A_raw_sweep` | 4,480 | 1,552 / 2,908 / 20 | 34.80% | `-0.1397R` | 0.805 | `-625.87R` | 627.83R |
| **`B_plus_displacement`** | 293 | 108 / 180 / 5 | **37.50%** | **`-0.0322R`** | **0.951** | **`-9.44R`** | **`20.34R`** |
| `C_plus_prem_disc` | 255 | 93 / 157 / 5 | 37.20% | `-0.0399R` | 0.939 | `-10.18R` | 21.67R |

**Finding:** Displacement confirmation produced the single largest gain (`+0.1075R` expectancy, `-96.8%` drawdown), while adding premium/discount slightly degraded `B`.
