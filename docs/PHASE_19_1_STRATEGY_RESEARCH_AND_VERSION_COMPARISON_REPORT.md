# Phase 19.1 — Strategy Research & Version Comparison Report

**Run ID:** `p191-20261223073808` | **Dataset:** `duckdb-exp-4b93ab118cc85666` (`252,869` bars)  
**Engine:** [research_19_1.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/research_19_1.py) (`15.09s` runtime)  
**Split:** Chronological `60%` train/select | `20%` walk-forward OOS | **`20%` UNTOUCHED FINAL HOLDOUT**

## 1. Readiness Tier Distribution (`210` Configurations Tested)

| Tier | Count |
|---|---:|
| `ROBUST_OOS_100PLUS` | `0` |
| **`STRONGER_OOS_50PLUS`** | **`1`** (`CF_TREND_FOLLOWING v1.0.0 SOLUSDT H1`) |
| `PRELIMINARY_OOS` | `16` |
| `FRAGILE_STRESS` | `8` |
| `INSUFFICIENT_SAMPLE` | `19` |
| `NEGATIVE_EXPECTANCY` | `166` |

## 2. Top Validated Configurations (Expanded Dataset)

| Strategy | Ver | Symbol | TF | Tier | OOS n | WR% | Exp R | 1.5x Stress | Untouched Holdout | Max DD | Dir |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---|
| `CF_VOL_EXPANSION` | `1.0.0` | `XRPUSDT` | `M15` | `PRELIMINARY_OOS` | `22` | `40.91%` | `+0.2961R` | `+0.2102R` | `-0.3290R` | `5.365R` | `NEG` |
| `CF_TREND_FOLLOWING` | `2.0.0` | `ETHUSDT` | `H4` | `PRELIMINARY_OOS` | `33` | `36.36%` | `+0.2942R` | `+0.2573R` | `+0.0482R` | `8.842R` | `SHORT` |
| `CF_MOMENTUM` | `2.0.0` | `ETHUSDT` | `H4` | `PRELIMINARY_OOS` | `35` | `40.00%` | `+0.2443R` | `+0.2018R` | `-0.7155R` | `9.236R` | `SHORT` |
| `CF_MOMENTUM` | `1.0.0` | `ETHUSDT` | `H4` | `PRELIMINARY_OOS` | `35` | `42.86%` | `+0.2389R` | `+0.1998R` | `-0.4126R` | `8.127R` | `BOTH` |
| `CF_PULLBACK_CONT` | `2.0.0` | `XRPUSDT` | `H4` | `PRELIMINARY_OOS` | `38` | `34.21%` | `+0.2275R` | `+0.1815R` | `-0.0129R` | `6.652R` | `SHORT` |
| `CF_RANGE_TRADING` | `1.0.0` | `BNBUSDT` | `H4` | `PRELIMINARY_OOS` | `19` | `42.11%` | `+0.2220R` | `+0.1592R` | `-0.0759R` | `4.416R` | `NEG` |
| `CF_PULLBACK_CONT` | `1.0.0` | `ETHUSDT` | `H4` | `PRELIMINARY_OOS` | `33` | `36.36%` | `+0.1900R` | `+0.1486R` | `+0.0789R` | `8.773R` | `BOTH` |
| `CF_TREND_FOLLOWING` | `1.0.0` | `SOLUSDT` | `H4` | `PRELIMINARY_OOS` | `32` | `37.50%` | `+0.1398R` | `+0.1074R` | `+0.3467R` | `7.285R` | `SHORT` |
| `CF_TREND_FOLLOWING` | `1.0.0` | `BNBUSDT` | `H4` | `PRELIMINARY_OOS` | `33` | `39.39%` | `+0.1344R` | `+0.0875R` | `+0.1440R` | `5.842R` | `BOTH` |
| **`CF_TREND_FOLLOWING`** | **`1.0.0`** | **`SOLUSDT`** | **`H1`** | **`STRONGER_OOS_50PLUS`** | **`79`** | **`35.44%`** | **`+0.0683R`** | **`+0.0071R`** | **`+0.0072R`** | **`10.02R`** | **`BOTH`** |

## 3. Anti-Overfitting Lesson

Expanding history `3.3x–5.0x` eliminated many small-sample `VALIDATED_OOS` illusions from Phase 18.2. Only `1` config (`CF_TREND_FOLLOWING v1.0.0 SOLUSDT H1`) survived `50+` OOS trades, `1.5x` cost stress, AND an untouched positive holdout (`96` trades, `+0.0072R`).
