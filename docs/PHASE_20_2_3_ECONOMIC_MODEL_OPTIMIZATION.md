# Phase 20.2.3 — Strategy-Specific & Direction-Specific ML (`p2023-20261223153254`)
**FIRST POSITIVE `BSS > 0` ACHIEVED BY DE-POOLING STRATEGIES & DIRECTIONS!!**

| Slice | Train n | Holdout n | Spec AUC | Univ AUC | AUC Δ | **BSS** | Top-10% Exp |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`LONG`-specific `LightGBM`** | `5,285` | `1,128` | **`0.5597`** | — | — | **`+0.0049`** | **`+0.3141R`** |
| `SHORT`-specific `LightGBM` | `5,203` | `1,483` | `0.4950` | — | — | `-0.0082` | `-0.0268R` |
| **`CF_MOMENTUM` `HistGB`** | — | — | **`0.5505`** | `0.5129` | **`+0.0376`** | **`+0.0032`** | — |
| **`CF_PULLBACK_CONT` `HistGB`** | — | — | `0.5335` | `0.5414` | `-0.0078` | **`+0.0028`** | — |
| **`CF_TREND_FOLLOWING` `HistGB`** | — | — | `0.5101` | `0.5218` | `-0.0117` | **`+0.0026`** | — |
| `CF_BREAKOUT_RETEST` `HistGB` | — | — | `0.5176` | `0.5330` | `-0.0154` | `-0.0002` | — |

Key discovery: **Pooling `LONG` and `SHORT` together was destroying calibration!** `LONG` LightGBM achieved `AUC 0.5597`, **`BSS +0.0049`**, and **`Top 10% +0.3141R`**.
