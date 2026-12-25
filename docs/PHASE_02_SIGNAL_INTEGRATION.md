# PHASE 02 — SIGNAL INTEGRATION

- Every `CausalPatternRecord` preserves `direction` separately from `lifecycle_state` (`FORMING` / `WAITING_FOR_CONFIRMATION` / `CONFIRMED`) and assigns deterministic 1h-bucket `event_cluster_id`.
- Unresolved opposing confirmed patterns set `consensus_direction = "WAIT_CONFLICT"` and `conflict_detected = True` (never forcing LONG/SHORT).
- Safety locks preserved: `shadow_mode = true`, `live_trading_enabled = false`, `adapter_capability = DATA_ONLY`, `auto_promotion_applied = false`.
