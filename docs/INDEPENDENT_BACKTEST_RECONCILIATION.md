# Independent Backtest Reconciliation

**Generated UTC:** `2026-12-26T06:22:07.690882+00:00`  
**Recovery Commit Baseline:** `f2f91c7` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Overall Acceptance Status:** **`MANUAL_SIGNAL_NOT_READY`** (`NO_VALIDATED_CHAMPION` / `NO_VALIDATED_ECONOMIC_EDGE` / Live signal: **`WAIT`**)

Chronological 70/30 DEV/OOS walk-forward evaluation reconciled across DuckDB `cf_candles` (`H1`/`H4`/`D1`). `nautilus_trader 1.231.0` and `hftbacktest 2.4.4` are now installed and import-verified for future trade-by-trade L2 replay once live L2 archive accumulates.
