# PHASE 04 — AI MODEL BENCHMARKS

Prior verified apples-to-apples `16F` benchmarks (`13,111` DuckDB trades, `PREVIOUSLY_INSPECTED` 60/20/20, `12`-bar embargo) retained without retraining on the same holdout:

- `LONG_CATBOOST_CLF_16F`: `AUC 0.5446` | `LONG_CATBOOST_ER_16F`: `Spearman +0.0619 (p=0.027)`, Top-5% `+0.2167R`
- `LONG_HISTGB_ER_16F`: Top-10% `+0.3146R` (`40.62%` WR)
- `SHORT_CATBOOST_CLF_16F`: `AUC 0.5196` | `SHORT_LGB_ER_16F`: `Spearman +0.0541 (p=0.048)`, Top-10% `+0.2570R (PF 1.400)`
