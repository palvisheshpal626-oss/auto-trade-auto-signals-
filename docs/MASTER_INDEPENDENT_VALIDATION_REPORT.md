# MASTER INDEPENDENT VALIDATION REPORT

**Generated:** 2026-12-23 UTC  
**Holdout Provenance:** `PREVIOUSLY_INSPECTED_CHRONOLOGICAL_60_20_20_EMBARGO_12`  
**Final LIVE Verdict:** **`NOT_READY_FOR_LIVE`**

## 1. Completed Independent Technical Validations

1. **Expired Signal Settlement Replay (`190 / 190`, `0` fetch failures):** Combined full economic `n=215` → `38.60%` WR, `-0.1662R`, `PF 0.706`, `total -35.7384R`, `maxDD 48.3609R` (`72` economic wins `> +0.05R`, `113` losses `< -0.05R`, `5` flat `|r| <= 0.05R`).
2. **Fixed `simulate_slice_fast()` Holding-Period Grid:** `M15 12h: -0.2407R (PF 0.722)` → `H1 24h: -0.0830R (PF 0.880)` → **`H4 48h: -0.0229R (PF 0.958)`**.
3. **Isolated Python `3.11.17` Subprocess Bridge (`fallback: false`):** Live verified `PyPortfolioOpt 1.6.0`, `ruptures v1.1.10`, and `CatBoost 1.2.10` (`LONG_CATBOOST_ER_16F` `Spearman +0.0619, p=0.027`; `SHORT_LGB_ER` Top-10% `+0.2570R, PF 1.400`).
4. **Live Post-Restart Runtime Proof:** `cf_scan_cycles` advanced **`119 → 121 → 122`** (`3` full post-restart cycles), `cf_signals` grew **`1,286 → 1,308 → 1,318`**, `cf_settlement_cursor` rotated **`0 → 2 → 15`**, coverage grew **`376 → 385 / 517`** (`382 OK, 2 STALE, 1 FAILED`).

## 2. Why `NOT_READY_FOR_LIVE` Remains Mandatory

- All ML benchmarks (`CatBoost`, `LightGBM`, `HistGB`, `XGBoost`) were evaluated on a `PREVIOUSLY_INSPECTED` historical holdout — fresh prospective `SHADOW` cohorts are required.
- Live `M15` economic expectancy remains negative (`-0.1662R`), `57/58` active setups fall below `min_reward_risk = 1.80`, and binary probability calibration remains `UNAVAILABLE` (BSS negative).
