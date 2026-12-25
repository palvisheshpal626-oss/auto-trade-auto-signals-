# Phase 18.2 — Feature Ablation (`MODEL A–F`) Report

**Source Table:** `cf_feature_ablations` (`60` persisted runs)  
**Leakage Policy:** Strict causal feature arrays; zero backfilled historical derivatives/macro series.

## 1. Classification Summary

| Classification | Count |
|---|---:|
| `BASELINE` | `12` |
| `VALIDATED_FEATURE` | `4` |
| `RESEARCH_ENRICHMENT_ONLY` | `12` |
| `REJECTED_FEATURE` | `31` |
| `INSUFFICIENT_SAMPLE` | `1` |

## 2. The 4 `VALIDATED_FEATURE` Improvements

| Model Variant | Strategy | Symbol | TF | OOS Trades | Win Rate | Expectancy | PF | Max DD | 1.5x Stress Exp |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `MODEL_B_VOL_CAP` | `CF_MOMENTUM` | `SOLUSDT` | `H1` | `50` | `40.00%` | `+0.2672R` | `1.407` | `6.733R` | `+0.2160R` |
| `MODEL_D_RVOL_1_1` | `CF_PULLBACK_CONTINUATION` | `BTCUSDT` | `H1` | `19` | `36.84%` | `+0.2148R` | `1.304` | `5.699R` | `+0.1548R` |
| `MODEL_D_RVOL_1_1` | `CF_PULLBACK_CONTINUATION` | `SOLUSDT` | `H1` | `28` | `35.71%` | `+0.1809R` | `1.255` | `4.189R` | `+0.1242R` |
| `MODEL_F_COMBINED` | `CF_BREAKOUT_RETEST` | `ETHUSDT` | `H1` | `27` | `33.33%` | `+0.1243R` | `1.191` | `6.394R` | `+0.0679R` |

## 3. Conclusion

Volatility capping (`MODEL_B_VOL_CAP`) and relative volume confirmation (`MODEL_D_RVOL_1_1`) produced genuine positive out-of-sample expectancy improvements that survived `1.5x` cost stress on specific H1 pairs, while `31` variants were honestly rejected as `REJECTED_FEATURE`. External macro/sentiment series remain `RESEARCH_ENRICHMENT_ONLY` until prospective forward timestamps accumulate.
