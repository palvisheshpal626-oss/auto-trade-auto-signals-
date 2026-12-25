# Phase 19.1 — Separate LONG/SHORT & Regime Validation Report

**Run ID:** `p191-20261223073808` | **Dataset:** `duckdb-exp-4b93ab118cc85666` (`252,869` bars)

## 1. Direction-Specific Validation Breakdown (`210` Configurations)

| Direction Status | Count | Share |
|---|---:|---:|
| **`SHORT_VALIDATED`** | **`66`** | `31.4%` |
| **`LONG_VALIDATED`** | **`6`** | `2.9%` |
| **`BOTH_VALIDATED`** | **`4`** | `1.9%` |
| `INSUFFICIENT_SAMPLE` | `48` | `22.9%` |
| `NEGATIVE_EXPECTANCY` | `86` | `41.0%` |

## 2. All 4 `BOTH_VALIDATED` Configurations

| Strategy | Ver | Symbol | TF | OOS n | Exp R | Untouched Holdout | LONG Exp | SHORT Exp | Tier |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| `CF_TREND_FOLLOWING` | `1.0.0` | `SOLUSDT` | `H1` | `79` | `+0.0683R` | `+0.0072R` | `+0.0907R` | `+0.0476R` | **`STRONGER_OOS_50PLUS`** |
| `CF_PULLBACK_CONTINUATION` | `1.0.0` | `ETHUSDT` | `H4` | `33` | `+0.1900R` | `+0.0789R` | `+0.1552R` | `+0.2228R` | `PRELIMINARY_OOS` |
| `CF_TREND_FOLLOWING` | `1.0.0` | `BNBUSDT` | `H4` | `33` | `+0.1344R` | `+0.1440R` | `+0.0193R` | `+0.2426R` | `PRELIMINARY_OOS` |
| `CF_MOMENTUM` | `1.0.0` | `ETHUSDT` | `H4` | `35` | `+0.2389R` | `-0.4126R` | `+0.0375R` | `+0.4780R` | `PRELIMINARY_OOS` |

## 3. Notable `LONG_VALIDATED` Configurations (`6` total)

- `CF_BREAKOUT_RETEST v2.0.0 BNBUSDT H1` (`LONG +0.3026R`, holdout `+0.2266R`, overall tier `FRAGILE_STRESS`)
- `CF_BREAKOUT_RETEST v1.0.0 BNBUSDT H1` (`LONG +0.2044R`, holdout `+0.1320R`, overall tier `FRAGILE_STRESS`)
- `CF_BREAKOUT_RETEST v2.0.0 ETHUSDT H1` (`LONG +0.1674R`, overall `NEGATIVE_EXPECTANCY`)
- `CF_TREND_FOLLOWING v2.0.0 SOLUSDT H1` (`LONG +0.1291R`, overall `FRAGILE_STRESS`)
- `CF_BREAKOUT_RETEST v1.0.0 ETHUSDT H1` (`LONG +0.1190R`, overall `NEGATIVE_EXPECTANCY`)
- `CF_BREAKOUT_RETEST v2.0.0 XRPUSDT H1` (`LONG +0.0311R`, holdout `+0.1026R`, overall `NEGATIVE_EXPECTANCY`)

## 4. Key Conclusion

Crypto Futures strategy performance exhibits **massive directional asymmetry** (`66` `SHORT_VALIDATED` vs `6` `LONG_VALIDATED` in the OOS window). Separate LONG/SHORT gating prevents weak sides from diluting validated sides.
