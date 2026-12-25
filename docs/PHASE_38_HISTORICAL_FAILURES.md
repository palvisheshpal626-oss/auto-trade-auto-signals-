# Phase 38 Historical Failures

**Engine Version:** `cf-reliability-v38.0.0`
**Generated (UTC):** `2026-12-25T13:38:04.671333+00:00`
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Phase 38 Status:** **`TECHNICAL_IMPLEMENTATION_COMPLETE`** | **Soak:** **`LONG_DURATION_TEST_INCOMPLETE`** | **Phase 39 Readiness:** **`NOT_READY_FOR_PHASE_39`**


Documented active external/operational issues: transient `httpcore.ReadTimeout` / `ConnectTimeout` on live public Binance probes in pytest, `CRITICAL_LOW_DISK` (`4.54 GB` free on `E:`), `189` unlearned expired settlements, Binance authenticated history `AUTHENTICATION_REQUIRED`, and `WinError 10048` port-8000 conflicts when duplicate uvicorn instances were launched alongside the running server.
