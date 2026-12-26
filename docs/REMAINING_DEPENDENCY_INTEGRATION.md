# Remaining Dependency Integration Status

**Generated UTC:** `2026-12-26T06:27:48.097419+00:00`  
**Worker PID:** `15056` (`shadow_live_worker_v1`)  
**Latest Heartbeat:** `[3, 'shadow_live_worker_v1', 15056, 3, 'ALIVE_READ_ONLY', '2026-12-26T06:27:53.241475+00:00']`  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Manual Signal Status:** **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`**

- **All 31 / 31 audited Python libraries are installed in `backend/.venv`.**
- `CatBoost 1.2.10`, `LightGBM 4.7.0`, `XGBoost 3.4.1`, and `LogReg` are **fully integrated with saved artifacts reloaded from disk for live inference**.
- `cryptofeed 3.0.5`, `nautilus_trader 1.231.0`, and `hftbacktest 2.4.4` are import-verified; full L2 replay/stream soak awaits continuous archive collection.
- `pip check` upstream notes preserved: `numpy 2.2.6` vs `vectorbt 1.2.2` (`>=2.4.6`) and `ccxt 4.5.99` (`charset_normalizer==3.4.7`) vs `htmldate`/`trafilatura`.
