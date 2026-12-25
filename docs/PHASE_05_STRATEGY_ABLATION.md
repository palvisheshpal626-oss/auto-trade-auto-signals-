# PHASE 05 — STRATEGY ABLATION

Matched DuckDB ablation (`BTC/ETH/SOL/BNB/XRP`, `H1`+`H4`, `15 bps` `1.0x` cost, **`as_of_funding_leakage_free = true`**):

| Variant | `n` | W / L / Flat | WR | Exp R (`1x`) | PF (`1x`) | Total R (`1x`) | Max DD (`1x`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `A_baseline_raw` | 3,996 | 1,411 / 2,563 / 22 | 35.51% | `-0.0783R` | 0.889 | `-313.00R` | 377.28R |
| `B_plus_taker_delta` | 2,026 | 731 / 1,281 / 14 | **36.33%** | **`-0.0729R`** | **0.897** | **`-147.73R`** | **`192.17R`** |
| `C_plus_funding_gate` | 2,026 | 731 / 1,281 / 14 | 36.33% | `-0.0729R` | 0.897 | `-147.73R` | 192.17R |

*(Note: `B` cut max drawdown by **`-49.1%`** at `1.0x` cost; no extreme funding `> 5 bps` occurred in this breakout subset.)*
