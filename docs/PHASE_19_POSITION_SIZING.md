# Phase 19 Position Sizing

**Verifier Version:** `cf-demo-execution-verifier-v19.0.0`
**Generated (UTC):** `2026-12-25T05:19:24.575481+00:00`
**Git Commit:** `ee7da87825521690ed9a9d3e069c76052e8577dc`
**MT5 DEMO Status:** **`MT5_DEMO_CONNECTED`** (`MetaQuotes-Demo`, `***3829`, `trade_mode=0`)
**Binance Futures DEMO Status:** **`BINANCE_DEMO_CREDENTIALS_REQUIRED`**
**DEMO Order Authorization:** **`DEMO_ORDER_AUTHORIZATION_REQUIRED`** (`0` orders submitted)
**Phase 18 Entry Gate:** **`PHASE_18_VALIDATION_PENDING`** (`p18-exploratory_-55c86881`)
**Safety Lock:** `live_trading_enabled = false`, `real_trading_authorized = false`, `auto_promotion_applied = false`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**


## Conservative Sizing
- Binance linear USDT-M sizing implemented in `calculate_binance_safe_quantity()` — includes RT fees & slippage, rounds down to `step_size`, and **rejects** if `min_qty` exceeds approved risk (`MIN_QTY_EXCEEDS_RISK`).
- MT5 sizing cross-checked read-only with `mt5.order_calc_margin()` and `mt5.order_calc_profit()` (`0.01` lot `EURUSD`: `$10.70` margin, `-$2.00` for 20-pip SL).
