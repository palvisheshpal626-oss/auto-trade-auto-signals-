# PHASE 03 — BACKTEST AND COST STRESS

`2.0x` cost stress (`30 bps` round-trip) vs `1.0x` (`15 bps`):

| Variant | Exp R (`1x`) | PF (`1x`) | Exp R (`2x`) | PF (`2x`) | Max DD (`2x`) |
|---|---:|---:|---:|---:|---:|
| `A_raw_sweep` | `-0.1397R` | 0.805 | `-0.2581R` | 0.675 | 1,158.13R |
| `B_plus_displacement` | **`-0.0322R`** | **0.951** | **`-0.1390R`** | **0.807** | **46.51R** |
| `C_plus_prem_disc` | `-0.0399R` | 0.939 | `-0.1471R` | 0.796 | 45.88R |

Every variant remains negative under `2.0x` cost stress (`TARGET_NOT_ACHIEVED`).
