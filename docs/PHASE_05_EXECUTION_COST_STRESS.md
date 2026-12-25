# PHASE 05 — EXECUTION COST STRESS

`2.0x` cost stress (`30 bps` round-trip) vs `1.0x` (`15 bps`):

| Variant | Exp R (`1x`) | PF (`1x`) | Exp R (`2x`) | PF (`2x`) | Max DD (`2x`) |
|---|---:|---:|---:|---:|---:|
| `A_baseline_raw` | `-0.0783R` | 0.889 | **`-0.1970R`** | **0.748** | 813.85R |
| `B_plus_taker_delta` | **`-0.0729R`** | **0.897** | `-0.2091R` | 0.736 | **436.11R** |
| `C_plus_funding_gate` | `-0.0729R` | 0.897 | `-0.2091R` | 0.736 | 436.11R |

Honest negative finding: taker-delta filtering slightly degraded expectancy under `2.0x` cost stress (`-0.2091R` vs `-0.1970R`).
