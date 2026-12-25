# PHASE 02 — ABLATION AND COST STRESS

Matched ablation across `5,399` real DuckDB `H1`+`H4` events (`15 bps` `1.0x` cost):

| Variant | `n` | W / L / Flat | WR | Expectancy R | PF | Total R | Max DD (R) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `A_raw` | 5,399 | 1,896 / 3,476 / 27 | 35.29% | `-0.1009R` | 0.857 | `-544.85R` | 550.51R |
| `B_struct_aligned` | 2,748 | 991 / 1,747 / 10 | 36.19% | `-0.0633R` | 0.909 | `-173.85R` | 204.17R |
| **`C_struct_plus_rvol`** | 2,121 | 772 / 1,342 / 7 | **36.52%** | **`-0.0472R`** | **0.932** | **`-100.02R`** | **`134.26R`** |

**Measured Incremental Gain:** Structure alignment + `RVOL >= 1.2` improved expectancy by **`+0.0537R`** and cut max drawdown by **`-75.6%`** (`550.51R → 134.26R`), though aggregate expectancy remains slightly negative (`-0.0472R`).
