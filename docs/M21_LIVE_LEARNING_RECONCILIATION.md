# M21 Live Learning Reconciliation

**Generated UTC:** `2026-12-26T06:34:04.514598+00:00`  
**Baseline Commit:** `032c62b` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`**

Exactly-once learning reconciliation verified in `PaperPositionLifecycle.reconcile_learning_once()` (second call returns `DUPLICATE_LEARNING_PREVENTED`). Existing `p35_learning_events` (`190` reconciled rows) remain intact.
