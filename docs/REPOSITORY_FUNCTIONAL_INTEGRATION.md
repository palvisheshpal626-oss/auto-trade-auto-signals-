# Repository & Framework Functional Integration

**Generated UTC:** `2026-12-26T06:34:04.514598+00:00`  
**Baseline Commit:** `032c62b` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`**

- **`CatBoost 1.2.10`**, **`LightGBM 4.7.0`**, **`XGBoost 3.4.1`**, and **`LogReg`** are fully saved to `data/models/shadow_v1/`, reloaded from disk, and executed live against closed Binance USD-M candles.
- **`cryptofeed 3.0.5`**, **`nautilus_trader 1.231.0`**, and **`hftbacktest 2.4.4`** are import-verified; full L2 replay awaits live archive accumulation.
