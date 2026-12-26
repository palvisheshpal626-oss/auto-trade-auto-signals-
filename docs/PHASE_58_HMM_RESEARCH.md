# Phase 58 — HMM Research

**Generated UTC:** `2026-12-26T05:29:04.227822+00:00`  
**Acceptance ID:** `p58acc-2910b80e6e6c`  
**SQLite `PRAGMA quick_check`:** `ok` (`p43_settlement_ledger=190`, `p35_immutable_predictions=5`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.8`, `execution_allowed=False`  
**Overall Verdict:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (`passed=25`, `failed=12`)

2-state `GaussianHMM` fit on DEV (`10537` bars), forward `predict_proba` on OOS (`4516` bars, `state0=0.8439`, `state1=0.1561`, `ms=269.7`, `smoothed_leakage=False`).
