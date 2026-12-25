# Phase 27 Regression Tests

**Engine Version:** `cf-cross-market-v27.0.0`
**Generated (UTC):** `2026-12-25T12:07:18.004451+00:00`
**Synchronized H1 Bars:** **`14,999`** | **Avg Alt↔BTC Corr:** **`0.7944`**
**Breadth (Latest H1):** `observed=42/311` (`missing=269`, `adv=15`, `dec=25`, **`35.71%` advancing**)
**Systemic Risk:** **`NORMAL`** | **Elapsed:** **`0.8s`**
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 28:** Not started automatically.


## Regression Suites
- New deterministic suite: `backend/tests/test_phase27_cross_market.py` (2 comprehensive test groups covering breadth with explicit missing exclusion, BTC beta/downside beta/residual, inferred rotation quadrants, 8h funding normalization, stablecoin depeg tiers, systemic risk levels, causal lead-lag correlation, and grounded MOTI summary).
- Full 52-suite `pytest` regression: **`202 passed, 0 failed, 236 warnings in 103.18s`** (exit code `0`).
