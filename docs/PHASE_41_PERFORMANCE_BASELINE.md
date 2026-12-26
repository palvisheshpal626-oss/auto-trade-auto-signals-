# Phase 41 — Performance Baseline (Truthful)

**Generated (UTC):** `2026-12-26T02:40:33.507212+00:00`  
**Economic Status:** `NOT_REACHED` (`ZERO_VALIDATED_STRATEGIES`)

Carried-forward verified baselines from Phase 32–40 (no new backtest fabricated in Phase 41):
- **Phase 32 Purged Walk-Forward (74,653 rows):**
  - `logreg` SHORT: AUC `0.5386`, BSS `+0.00186`, WR `54.30%`, PF `1.0720`
  - `logreg` LONG: AUC `0.5322`
- **Phase 34 Independent Validation (8 frozen strategies, 5,000-path block bootstrap, DSR):**
  - Passed: **`0 / 8`**
- **Phase 35 Prospective Online Learning (River delayed-feedback):**
  - LONG AUC `0.4814`, SHORT AUC `0.4903`, negative BSS -> `NO_VERIFIED_IMPROVEMENT`
- **Phase 40 Acceptance Level:** `LEVEL 2: SHADOW_RESEARCH_SIGNALS` (`TECHNICAL_ACCEPTANCE_PASSED`, `NOT_READY_FOR_LIVE_EXECUTION`)

Research targets (`60–70%` economic win rate, `80%` stretch goal) remain **unmet** and must only be pursued through genuine edge research in Phases 42–59.

## Safety Lock Verification
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
