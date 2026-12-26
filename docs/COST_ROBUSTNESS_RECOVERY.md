# Cost Robustness Recovery (10 / 20 / 30 bps)

**Generated UTC:** `2026-12-26T06:05:41.209479+00:00`  
**Baseline Commit:** `e09b79d` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (exploratory leads require prospective multi-regime validation before promotion)

- **Primary finding:** Lower-frequency `D1` setups (`hold=7d`) absorb 10–30 bps round-trip costs far better than short-horizon `H1` scalps.
- **`14 / 84`** tested `(TF, symbol, strategy)` pairs stayed positive at 20 bps with `n >= 30` and `WR >= 50%` (exploratory only — regime risk applies).
