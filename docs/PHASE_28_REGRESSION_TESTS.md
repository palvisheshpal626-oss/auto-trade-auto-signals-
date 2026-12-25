# Phase 28 Regression Tests

**Engine Version:** `cf-alpha-discovery-v28.0.0`
**Generated (UTC):** `2026-12-25T12:13:10.077117+00:00`
**Factor-Horizon Tests:** **`30`** | **BH-FDR Significant (`q<=0.05`):** **`12`** | **Elapsed:** **`0.6s`**
**Best Raw Factor:** **`EMA_GAP (24h)`** (Spearman IC `-0.03776`, `q=0.00012`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 29:** Not started automatically.


## Regression Suites
- New deterministic suite: `backend/tests/test_phase28_alpha_discovery.py` (2 comprehensive test groups covering AST expression sandbox safety, depth limits, unsafe call rejection, IC, quantile monotonicity, redundancy detection, SQLite factor registry persistence, and grounded MOTI summary).
- Full 53-suite `pytest` regression: **`204 passed, 0 failed, 228 warnings in 77.56s`** (exit code `0`).
