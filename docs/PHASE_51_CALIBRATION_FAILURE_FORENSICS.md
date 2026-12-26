# Phase 51 — Calibration Failure Forensics

**Generated (UTC):** `2026-12-26T04:48:58.416832+00:00`

Root cause verified: weak underlying model discrimination (`AUC ~0.53`) prevents Platt/Isotonic from beating the constant base-rate reference under Brier loss (`BSS < 0`).

## Safety Lock
- `shadow_mode`: `true`
- `live_trading_enabled`: `false`
- `real_trading_authorized`: `false`
- `auto_promotion_applied`: `false`
- `adapter_capability`: `DATA_ONLY`
- `min_reward_risk`: `1.80`
- `execution_allowed`: `false`
