# MASTER FINAL PERFORMANCE SCORECARD

**Project:** `E:\AI tool for tr`  
**Generated:** 2026-12-23 UTC  
**Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false`  
**Final LIVE Verdict:** **`NOT_READY_FOR_LIVE`**

| Dimension | Latest Verified Metric | Status |
|---|---|---|
| Live `cf_scan_cycles` | **`122`** (`3` full post-restart cycles verified) | **RUNTIME_VERIFIED** |
| Live `cf_signals` | **`1,318`** | **RUNTIME_VERIFIED** |
| `cf_settlement_cursor` | `[[1, 15, "2026-12-23T16:28:18.534450+00:00"]]` | **RUNTIME_VERIFIED** |
| Coverage (`cf_coverage_symbols`) | **`385 / 517`** (`382 OK`, `2 STALE`, `1 FAILED`) | **PERFORMANCE_VALIDATION_PENDING** |
| Combined Economic WR (`n=215`) | `38.60%` (`72` eco wins / `113` eco losses / `5` flat in settled `n=190`) | **TARGET_NOT_ACHIEVED** |
| Combined Expectancy / PF | `-0.1662R` / `0.706` (`-35.7384R` total) | **TARGET_NOT_ACHIEVED** |
| `LONG_CATBOOST_CLF_16F` | `AUC 0.5446` (`+0.0160` vs `LGB`) | **PERFORMANCE_VALIDATION_PENDING** |
| `LONG_CATBOOST_ER_16F` | `Spearman +0.0619 (p=0.027)`, Top-5% `+0.2167R` | **PERFORMANCE_VALIDATION_PENDING** |
| `SHORT_LGB_ER_16F` | `Spearman +0.0541 (p=0.048)`, Top-10% **`+0.2570R` (`PF 1.400`)** | **PERFORMANCE_VALIDATION_PENDING** |
| `Py311QuantBridge` v`1.0.0` | `health`, `portfolio_hrp`, `causal_changepoint` (`fallback: false`) | **RUNTIME_VERIFIED** |
| `signal_aggregator.py` | Cluster IDs + conflict `WAIT` retention | **IMPLEMENTED** |
| TypeScript (`npx tsc --noEmit`) | Exit `0` (`0` errors) | **INDEPENDENTLY_VALIDATED** |
| **Full 21-suite `pytest` regression** | **`82 passed, 0 failed in 40.98s`** (single invocation) | **INDEPENDENTLY_VALIDATED** |
| Historical MT5/M19/Exch | `mt5_synced_deals=27`, `m19_trades=16`, `m19_orders=28`, `exch_orders=0` | **INDEPENDENTLY_VALIDATED** |
| **50% / 60% / 70% / 80%+ live WR** | Not achieved prospectively | **`TARGET_NOT_ACHIEVED`** |
| **Live Account Readiness** | Safety locked | **`NOT_READY_FOR_LIVE`** |
