# Phase 19 Mt5 Connection

**Verifier Version:** `cf-demo-execution-verifier-v19.0.0`
**Generated (UTC):** `2026-12-25T05:19:24.575481+00:00`
**Git Commit:** `ee7da87825521690ed9a9d3e069c76052e8577dc`
**MT5 DEMO Status:** **`MT5_DEMO_CONNECTED`** (`MetaQuotes-Demo`, `***3829`, `trade_mode=0`)
**Binance Futures DEMO Status:** **`BINANCE_DEMO_CREDENTIALS_REQUIRED`**
**DEMO Order Authorization:** **`DEMO_ORDER_AUTHORIZATION_REQUIRED`** (`0` orders submitted)
**Phase 18 Entry Gate:** **`PHASE_18_VALIDATION_PENDING`** (`p18-exploratory_-55c86881`)
**Safety Lock:** `live_trading_enabled = false`, `real_trading_authorized = false`, `auto_promotion_applied = false`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**


## Live Read-Only MT5 DEMO Verification
- Connected: **`True`** | Is DEMO (`trade_mode=0`): **`True`**
- Server: `MetaQuotes-Demo` | Login: `***3829` | Currency: `USD`
- Balance: **`96033.43`** | Equity: **`96033.43`** | Free Margin: **`96033.43`** | Leverage: `1:100`
- `account_trade_allowed`: **`True`** | `terminal_trade_allowed`: **`True`** (10027 restriction NOT currently active)
- Open positions: **`0`** | Pending orders: **`0`**
- `EURUSD` specs: `contract_size=100000.0`, `tick_size=1e-05`, `tick_value=1.0`, `vol_min=0.01`, `vol_step=0.01`, `filling_mode=1`, `stops_level=0`
- `mt5.order_calc_margin(BUY, EURUSD, 0.01)`: **`$10.7`**
- `mt5.order_calc_profit(BUY, EURUSD, 0.01, -20 pips)`: **`$-2.0`**
