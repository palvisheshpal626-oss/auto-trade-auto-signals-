# Phase 28 Probability Calibration

**Engine Version:** `cf-alpha-discovery-v28.0.0`
**Generated (UTC):** `2026-12-25T12:13:10.077117+00:00`
**Factor-Horizon Tests:** **`30`** | **BH-FDR Significant (`q<=0.05`):** **`12`** | **Elapsed:** **`0.6s`**
**Best Raw Factor:** **`EMA_GAP (24h)`** (Spearman IC `-0.03776`, `q=0.00012`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 29:** Not started automatically.


## Status: `IMPLEMENTATION_COMPLETE` / `RESEARCH_ONLY`
- Implemented in `backend/app/core/alpha_discovery_engine.py` (`cf-alpha-discovery-v28.0.0`).
- Evaluated `30` factor-horizon tests (`12` BH-FDR sig); multivariate benchmark did not beat baseline (`0.5208` vs `0.5133`).
- Live trading remains strictly disabled (`shadow_mode=true`, `live_trading_enabled=false`).
