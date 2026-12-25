# Phase 19.1 — Fincept Feature Ablation Revalidation Report

**Adapter Version:** `cf-fincept-cleanroom-v1.1.0` (`10/10 AVAILABLE`, zero AGPL-3.0 code copied)  
**Expanded Dataset:** `duckdb-exp-4b93ab118cc85666` (`15,000` H1 bars per symbol)

## 1. Priority Feature Revalidation (Phase 18.2 vs Expanded 15,000-Bar History)

| Feature | Strategy | Symbol | TF | Baseline OOS Exp | Enhanced OOS Exp | Delta R | Untouched Holdout | Expanded Verdict |
|---|---|---|---|---:|---:|---:|---:|---|
| `MODEL_B_VOL_CAP` | `CF_MOMENTUM` | `BTCUSDT` | `H1` | `-0.0380R` | `-0.1169R` | `-0.0789R` | `-0.2431R` | `NOT_CONFIRMED_EXPANDED` |
| `MODEL_B_VOL_CAP` | `CF_MOMENTUM` | `SOLUSDT` | `H1` | `-0.0446R` | `-0.0644R` | `-0.0198R` | `+0.1694R` | `NOT_CONFIRMED_EXPANDED` |
| `MODEL_D_RVOL_1_1` | `CF_PULLBACK_CONT` | `BTCUSDT` | `H1` | `-0.3047R` | `-0.2535R` | `+0.0512R` | `+0.0258R` | `NOT_CONFIRMED_EXPANDED` |
| **`MODEL_D_RVOL_1_1`** | **`CF_PULLBACK_CONT`** | **`SOLUSDT`** | **`H1`** | **`-0.0141R`** | **`+0.0070R`** | **`+0.0211R`** | **`+0.0133R`** | **`REVALIDATED_POSITIVE`** |

## 2. Scientific Integrity Takeaway

- `MODEL_B_VOL_CAP` (which looked strong on `4,500` bars in Phase 18.2 at `+0.2672R`) **did NOT generalize** to `15,000` bars on `SOLUSDT H1` (`-0.0644R` OOS, though holdout was `+0.1694R`).
- **`MODEL_D_RVOL_1_1`** consistently improved `CF_PULLBACK_CONTINUATION` expectancy on **both** `BTCUSDT H1` (`+0.0512R` lift) and `SOLUSDT H1` (`+0.0211R` lift, **positive on BOTH OOS `+0.0070R` and untouched holdout `+0.0133R`**).
- External macro/sentiment feeds (`CFTC`, `VIX`, `Fear & Greed`, `Stablecoin`) remain strictly `RESEARCH_ENRICHMENT_ONLY` until prospective point-in-time observations accumulate.
