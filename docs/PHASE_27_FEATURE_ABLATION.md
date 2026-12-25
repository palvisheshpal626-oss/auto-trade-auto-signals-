# Phase 27 Feature Ablation

**Engine Version:** `cf-cross-market-v27.0.0`
**Generated (UTC):** `2026-12-25T12:07:18.004451+00:00`
**Synchronized H1 Bars:** **`14,999`** | **Avg Alt↔BTC Corr:** **`0.7944`**
**Breadth (Latest H1):** `observed=42/311` (`missing=269`, `adv=15`, `dec=25`, **`35.71%` advancing**)
**Systemic Risk:** **`NORMAL`** | **Elapsed:** **`0.8s`**
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 28:** Not started automatically.


## Chronological Purged Feature Ablation (`purge=48`, `total=14,892`, `test=4,420`, `test_WR=36.58%`)
| Feature Set | Features | ROC-AUC | Brier | BSS |
| --- | --- | --- | --- | --- |
| A_INSTRUMENT_ONLY | 5 | 0.5282 | 0.23209 | -0.00041 |
| B_PLUS_BTC_ETH_CONTEXT | 8 | 0.5633 | 0.22898 | 0.01303 |
| C_PLUS_REL_STRENGTH_BREADTH | 7 | 0.5321 | 0.23185 | 0.00065 |
| D_COMBINED_CROSS_MARKET | 10 | 0.5718 | 0.22844 | 0.01536 |

**Key Finding:** Adding BTC/ETH + RS + breadth lifted `LightGBM` `ROC-AUC` from **`0.5282 → 0.5718` (`+0.0436`)** and `BSS` from **`-0.00041 → +0.01536`**. Still `RESEARCH_ONLY` — far below 60/70/80% economic win-rate targets.
