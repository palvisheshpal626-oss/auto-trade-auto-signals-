# PHASE 04 — TRANSACTION COST STRESS

`2.0x` cost stress (`30 bps` round-trip) vs `1.0x` (`15 bps`):

| Variant | Exp R (`1x`) | PF (`1x`) | Exp R (`2x`) | PF (`2x`) | Max DD (`2x`) |
|---|---:|---:|---:|---:|---:|
| `A_single_tf_H1_baseline` | `-0.0901R` | 0.882 | `-0.2285R` | 0.735 | 2,237.47R |
| `B_H1_plus_H4_trend` | `-0.0427R` | 0.944 | `-0.1783R` | 0.790 | 1,030.52R |
| `C_H1_plus_D1_trend` | `-0.0644R` | 0.915 | `-0.1999R` | 0.766 | 1,032.13R |
| **`D_H1_plus_H4_and_D1_aligned`** | **`-0.0362R`** | **0.952** | **`-0.1655R`** | **0.804** | **612.02R** |

All variants remain negative under `2.0x` cost stress (`TARGET_NOT_ACHIEVED`).
