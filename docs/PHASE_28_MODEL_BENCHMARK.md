# Phase 28 Model Benchmark

**Engine Version:** `cf-alpha-discovery-v28.0.0`
**Generated (UTC):** `2026-12-25T12:13:10.077117+00:00`
**Factor-Horizon Tests:** **`30`** | **BH-FDR Significant (`q<=0.05`):** **`12`** | **Elapsed:** **`0.6s`**
**Best Raw Factor:** **`EMA_GAP (24h)`** (Spearman IC `-0.03776`, `q=0.00012`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 29:** Not started automatically.


## Purged Chronological `LightGBM` Benchmark (`purge=24`, forward `12h` positive return)
| Model | ROC-AUC | BSS |
| --- | ---: | ---: |
| `baseline_4feat` | `0.5208` | `-0.00698` |
| `factor_enhanced_10feat` | `0.5133` | `-0.01269` |

**Honest Result:** Univariate IC significance (`12/30` FDR) did **not** improve out-of-sample multivariate AUC (`0.5208 -> 0.5133`). **Baseline retained; zero factors auto-promoted.**
