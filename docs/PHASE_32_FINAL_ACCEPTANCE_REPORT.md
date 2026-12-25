# Phase 32 Final Acceptance Report

**Engine Version:** `cf-directional-ml-v32.0.0`
**Generated (UTC):** `2026-12-25T12:44:32.079393+00:00`
**Dataset Hash:** `1fce5c93688fe172f9ea899a7d683e5bf9d5cb833177c6dff37c0e86e78f87ef`
**Universe:** `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT` (`74,653` pooled closed H1 rows)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **Win-Rate Milestones:** **`TARGET_NOT_ACHIEVED`** | **Phase 33:** Not started automatically.


### Summary
- **Technical acceptance:** `PASS` (causal engine, verified 74,653-row experiment, governed contracts, tests, 51 reports).
- **Performance acceptance:** `NOT_ACHIEVED` (`50/60/70/80%` milestones = `TARGET_NOT_ACHIEVED`; real-account verdict = `NOT_READY_FOR_LIVE`).
- **Key empirical finding:** Simpler linear models (`logreg`/`ridge`) outperformed boosted trees (`hgb`/`lgb`/`xgb`) on both LONG and SHORT out-of-sample. `logreg` SHORT achieved `AUC=0.5386`, `BSS=+0.00186`, `WR=0.5430`, `PF=1.0720`, but high cross-fold variance (`0.4700–0.5823`) precludes promotion.

### Milestones
| Milestone | Target WR | Observed Ensemble LONG WR (95% CI) | Mean Net Return | Status |
| :--- | ---: | :--- | ---: | :--- |
| `50pct` | 0.50 | 0.4591 (0.4496–0.4686) | -0.000865 | **`TARGET_NOT_ACHIEVED`** |
| `60pct` | 0.60 | 0.4591 (0.4496–0.4686) | -0.000865 | **`TARGET_NOT_ACHIEVED`** |
| `70pct` | 0.70 | 0.4591 (0.4496–0.4686) | -0.000865 | **`TARGET_NOT_ACHIEVED`** |
| `80pct` | 0.80 | 0.4591 (0.4496–0.4686) | -0.000865 | **`TARGET_NOT_ACHIEVED`** |

### Safety Lock
All hard locks remain intact. Phase 33 not started automatically.
