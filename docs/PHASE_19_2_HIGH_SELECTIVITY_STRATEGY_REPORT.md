# Phase 19.2 — High-Selectivity Strategy Research Report

**Run ID:** `p192-20261223075858` | **Dataset:** `duckdb-exp-4b93ab118cc85666`  
**Method:** `3_FOLD_EXPANDING_WF_6BAR_EMBARGO_PLUS_20PCT_UNTOUCHED_HOLDOUT` (`25` experiments on Candidates A–E)

## 1. Strongest Validated Challengers (`STRONGER_OOS_50PLUS`)

| Candidate | Strategy | Symbol | TF | Filter | WF n | WR% | WF Exp R | Δ vs Base | 1.5x Stress | Holdout Exp | Max DD | Tier |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| **`CANDIDATE_E`** | `CF_TREND_FOLLOWING` | `BNBUSDT` | `H4` | `BASELINE` | `87` | `36.78%` | `+0.1707R` | `0.0000R` | `+0.1425R` | `+0.1440R` | `7.264R` | `STRONGER_OOS_50PLUS` |
| **`CANDIDATE_E`** | `CF_TREND_FOLLOWING` | `BNBUSDT` | `H4` | `H1_REGIME_ALIGNED` | `84` | `38.10%` | `+0.2129R` | `+0.0422R` | `+0.1846R` | `+0.1752R` | `6.153R` | `STRONGER_OOS_50PLUS` |
| **`CANDIDATE_E`** | `CF_TREND_FOLLOWING` | `BNBUSDT` | `H4` | **`H2_RVOL_1_1`** | **`72`** | **`41.67%`** | **`+0.3071R`** | **`+0.1364R`** | **`+0.2780R`** | **`+0.2261R`** | **`6.043R`** | **`STRONGER_OOS_50PLUS`** |
| **`CANDIDATE_E`** | `CF_TREND_FOLLOWING` | `BNBUSDT` | `H4` | `H3_VOL_CAP` | `85` | `37.65%` | `+0.1941R` | `+0.0234R` | `+0.1656R` | `+0.0440R` | `7.264R` | `STRONGER_OOS_50PLUS` |
| **`CANDIDATE_E`** | `CF_TREND_FOLLOWING` | `BNBUSDT` | `H4` | **`H4_COMBINED`** | **`69`** | **`43.48%`** | **`+0.3573R`** | **`+0.1866R`** | **`+0.3276R`** | **`+0.0856R`** | **`6.043R`** | **`STRONGER_OOS_50PLUS`** |
| **`CANDIDATE_C`** | `CF_TREND_FOLLOWING` | `SOLUSDT` | `H4` | `BASELINE` | `74` | `36.49%` | `+0.0946R` | `0.0000R` | `+0.0771R` | `+0.3080R` | `7.657R` | `STRONGER_OOS_50PLUS` |

## 2. Candidates Failing Untouched Holdout (`HOLDOUT_FAILED`)

- `CANDIDATE_A` (`CF_TREND_FOLLOWING SOLUSDT H1`) + `H2_RVOL_1_1`: WF `+0.0479R` → **holdout `-0.1524R` (`HOLDOUT_FAILED`)**.
- `CANDIDATE_B` (`CF_PULLBACK_CONT SOLUSDT H1`) + `H4_COMBINED`: WF `+0.1523R` → **holdout `-0.6682R` (`HOLDOUT_FAILED`)**.
- `CANDIDATE_D` (`CF_PULLBACK_CONT ETHUSDT H4`) + `H1/H2/H4`: positive WF (`+0.126R` to `+0.527R`) → **all negative holdout (`-0.185R` to `-0.407R`, `HOLDOUT_FAILED`)**.

## 3. 70–80%+ Win-Rate Target Verdict

**`TARGET_NOT_ACHIEVED`**. Highest validated challenger win rate across 3-fold WF + positive holdout was **`43.48%`** (`CANDIDATE_E H4_COMBINED`, `+0.3573R`, `69` WF trades, DD `6.043R`).
