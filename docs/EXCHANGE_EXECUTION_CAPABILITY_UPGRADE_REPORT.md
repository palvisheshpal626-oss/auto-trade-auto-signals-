# Exchange Execution Capability Upgrade Report

**Date:** 2026-12-20  
**Project:** `E:\AI tool for tr`  
**Operating Mode:** `MT5_DEMO` operational (`allow_live_execution=false`, `MT5_LIVE` permanently disabled). Binance Spot & Binance USD-M Futures real trading remain **disabled by default** until API credentials are configured, permissions verified, and explicitly authorized. Zero real or forced orders were placed.

---

## 1. Provider Audit & Current Capability Matrix

Live response from `GET /api/v1/exchange/providers` (`HTTP 200`):

| Provider | Environment | Market Data | Historical Candles | Live Ticks | Execution Capability | Execution Available | Live Enabled | Configured | Verified | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| `mt5_broker_terminal` (`MetaQuotes-Demo`) | `MT5_DEMO` | YES | YES | YES | `DEMO_EXECUTABLE` | `true` | `false` | YES (IPC) | Live connected (UI table shows `NO` as optional field omitted on MT5 row) | `MT5 LIVE permanently disabled (allow_live_execution=false).` |
| `binance_spot_public` (`Binance Spot`) | `DISABLED` | YES | YES | YES | `DATA_ONLY` | `false` | `false` | `false` | `false` | Dedicated Spot REST adapter implemented; configure Testnet or read-only Live keys & verify to enable. |
| `binance_futures_public` (`Binance USD-M Futures`) | `DISABLED` | YES | YES | YES | `DATA_ONLY` | `false` | `false` | `false` | `false` | Dedicated USD-M Futures adapter implemented (isolated margin/positions/funding); configure Testnet or Live keys & verify. |
| `biquote_market_data` (`biquote.io`) | `READ_ONLY` | YES | YES | YES | `DATA_ONLY` | `false` | `false` | `true` | `true` | Read-only public market data & economic calendar API (no order execution endpoints exist). |

### Audit Gaps Identified & Remediated
- **Before:** Registry hardcoded `DATA_ONLY` for all external Crypto/Forex venues; no signed Spot or Futures execution adapters existed; no encrypted local credential vault existed; M18 assumed MT5 broker symbol specs & `order_calc_profit()`; `/execution` showed only MT5 DEMO.
- **After:** Isolated Spot & Futures adapters, encrypted DPAPI/Fernet credential vault, HMAC-SHA256 signing & official filter validation, isolated SQLite tables (`exch_*`), M18 25-rule risk firewall support for exchange venues, upgraded registry capability badges (`DEMO_EXECUTABLE`, `LIVE_EXECUTABLE`, `DATA_ONLY`, `DISABLED`, `UNSUPPORTED`), `/api/v1/exchange/*` REST API, and strictly separated account panels on `/execution`.

---

## 2. Implemented Backend Architecture

### New Modules
1. **`backend/app/execution/exchange_models.py`** — Typed Pydantic v2 contracts (`ExchangeVenue`, `ExchangeEnvironment`, `ExecutionCapability`, `ExchangeSymbolRules`, `ExchangeBalance`, `ExchangePermissionStatus`, `ExchangeVenueStatus`, `ExchangeAccountSummary`, `ExchangeOrderRequest`, `ExchangeOrderRecord`, `ExchangePositionRecord`, `ExchangeTradeRecord`, `ExchangeReconciliationResult`).
2. **`backend/app/execution/binance_signing.py`** — Pure HMAC-SHA256 signing (`build_signed_query`), Decimal-exact `round_step_size`, `validate_binance_filters` (`LOT_SIZE`, `MARKET_LOT_SIZE`, `PRICE_FILTER`, `NOTIONAL` / `MIN_NOTIONAL`), and `mask_api_key`.
3. **`backend/app/execution/exchange_credentials.py`** — `ExchangeCredentialVault` storing Spot & Futures keys separately. Priority: Environment variables (`Settings`) → Windows DPAPI (`win32crypt.CryptProtectData`, available on this host) → Fernet fallback (`cryptography`). Raw secrets are never logged or returned.
4. **`backend/app/execution/exchange_store.py`** — `ExchangeExecutionStore` creating isolated SQLite tables (`exch_account_snapshots`, `exch_orders`, `exch_positions`, `exch_trades`, `exch_reconciliation_events`). Zero rows shared with `m19_trades` or `mt5_synced_deals`.
5. **`backend/app/execution/binance_spot_adapter.py`** — Dedicated official Spot REST v3 adapter (`https://testnet.binance.vision/api/v3` / `https://api.binance.com/api/v3`):
   - Credential verification + live `/sapi/v1/account/apiRestrictions` withdrawal check (blocks activation if `enableWithdrawals=true`, marks `DISABLED`).
   - Symbol rules & filter validation (`minQty`, `maxQty`, `stepSize`, `tickSize`, `minNotional`).
   - `/order/test` (zero-fill default) using `round_step_size(book[0] * 0.95, tick_size)` + real order placement (gated by authorization flags on Live).
   - Order status, cancellation, open orders, account balances, executed trades, fees, FIFO realized P&L calculation.
6. **`backend/app/execution/binance_futures_adapter.py`** — Dedicated official USD-M Futures REST adapter (`https://testnet.binancefuture.com` / `https://fapi.binance.com`):
   - Account info, wallet balance, margin balance, available margin, used margin, unrealized P&L.
   - Position mode (`ONE_WAY` / `HEDGE` via `/fapi/v1/positionSide/dual`).
   - Position info & leverage (`/fapi/v2/positionRisk`), income ledger (`REALIZED_PNL`, `COMMISSION`, `FUNDING_FEE` via `/fapi/v1/income`).
   - `/fapi/v1/order/test`, order placement, cancellation, status, executed trades (`/fapi/v1/userTrades`), protective `STOP_MARKET` & `TAKE_PROFIT_MARKET` `reduceOnly` orders (`place_protective_orders`).
7. **`backend/app/execution/exchange_orchestrator.py`** — Coordinates adapters behind **M18 25-Rule Risk Firewall** (`R01` kill switch, `R04` duplicate idempotency key, `R05` quote freshness, `R06` spread, `R07` slippage, `R10–R12` daily/weekly/total drawdown, `R17–R19` SL/TP & R:R, `R20` exchange stepSize/minQty/minNotional position sizing, `R21` margin check, `R22–R24` exposure caps) and handles per-venue sync + order/position reconciliation.
8. **`backend/app/api/exchange_execution_routes.py`** — Full REST API mounted in `main.py` under `/api/v1/exchange/*`:
   - `GET /api/v1/exchange/providers`
   - `GET /api/v1/exchange/{venue}/status`
   - `POST /api/v1/exchange/{venue}/credentials`
   - `DELETE /api/v1/exchange/{venue}/credentials`
   - `POST /api/v1/exchange/{venue}/verify`
   - `GET /api/v1/exchange/{venue}/account`
   - `GET /api/v1/exchange/{venue}/symbol-rules/{symbol}`
   - `GET /api/v1/exchange/{venue}/orders`
   - `GET /api/v1/exchange/{venue}/open-orders`
   - `GET /api/v1/exchange/{venue}/positions`
   - `GET /api/v1/exchange/{venue}/trades`
   - `GET /api/v1/exchange/{venue}/income`
   - `POST /api/v1/exchange/{venue}/sync`
   - `POST /api/v1/exchange/{venue}/orders` (defaults to `test_only=true`)
   - `DELETE /api/v1/exchange/{venue}/orders/{symbol}/{order_id}`
   - `POST /api/v1/exchange/{venue}/reconcile`

### Existing Files Updated
- `backend/app/config.py` — added masked `SecretStr` settings for Spot and Futures (default `DISABLED`).
- `backend/app/core/container.py` & `backend/app/main.py` — wired `exchange_execution` and router.
- `backend/app/risk/models.py` & `backend/app/risk/engine.py` — added `provider` and `symbol_spec_override` with exchange-native `round_step_size` / `minQty` / `minNotional` sizing in `R20` (skipping MT5 `order_calc_profit` strictly for non-MT5 venues).
- `backend/app/market_data/registry.py` & `backend/app/api/market_routes.py` — upgraded `TradingStatus` (`DEMO_EXECUTABLE`, `LIVE_EXECUTABLE`, `DATA_ONLY`, `DISABLED`, `UNSUPPORTED`); MT5 connected symbols now report `DEMO_EXECUTABLE`, external Binance symbols derive status from verified adapter state, `biquote.io` stays `DATA_ONLY`.
- `frontend/src/lib/marketRegistry.tsx`, `frontend/src/components/GlobalMarketSelector.tsx`, `frontend/src/components/StatusBadge.tsx` — updated badge colors/types.
- `frontend/src/components/ExchangeAccountPanels.tsx` & `frontend/src/app/execution/page.tsx` — added 4-tab isolated venue switcher (`MT5 DEMO Account`, `Binance Spot (Isolated)`, `Binance Futures (Isolated)`, `Provider Capability Matrix`) with DPAPI credential form and withdrawal warnings.

---

## 3. Live & Automated Verification Results

### Live API Probes (`2026-12-20`)
- `GET /api/v1/system/status`: HTTP `200`, `MT5: connected`
- `GET /api/v1/exchange/providers`: HTTP `200`, 4 providers accurately reported
- `GET /api/v1/exchange/binance-spot/symbol-rules/BTCUSDT`: HTTP `200` (`tick_size=0.01`, `step_size=1e-05`, `min_qty=1e-05`, `max_qty=9000.0`, `min_notional=5.0`, `order_types=["LIMIT","LIMIT_MAKER","MARKET","STOP_LOSS","STOP_LOSS_LIMIT","TAKE_PROFIT","TAKE_PROFIT_LIMIT"]`)
- `GET /api/v1/exchange/binance-futures/symbol-rules/BTCUSDT`: HTTP `200` (`contract_type="PERPETUAL"`, `margin_asset="USDT"`, `tick_size=0.1`, `step_size=0.001`, `min_qty=0.001`, `max_qty=1000.0`, `min_notional=50.0`, `order_types=["LIMIT","MARKET","STOP","STOP_MARKET","TAKE_PROFIT","TAKE_PROFIT_MARKET","TRAILING_STOP_MARKET"]`)
- `GET /api/v1/market/registry?search=BTCUSDT`: all 6 returned rows `DATA_ONLY`, `execution_available=false`
- `GET /api/v1/market/registry?search=XAUUSD`: `mt5:MetaQuotes-Demo:XAUUSD` = `DEMO_EXECUTABLE` (`exec=true`); Binance/biquote entries = `DATA_ONLY` (`exec=false`)
- `GET /api/v1/system/settings`: masked summary only (`binance_spot_configured=false`, `binance_spot_environment="DISABLED"`, `binance_futures_configured=false`, `binance_futures_environment="DISABLED"`)
- Chart regression: `GET /api/v1/analysis/chart-data/1INCHUSDT?provider=binance_spot_public&market=CRYPTO_SPOT&timeframe=M15&count=5` → HTTP `200`, `prov=binance_spot_public`, `bars=5`

### Tests & Build
- `pytest tests/test_exchange_execution_architecture.py -q` (after `round_step_size` fix): **`4 passed in 3.76s`**
  - Covers DPAPI/Fernet encryption (no plaintext secret on disk), Spot/Futures isolation, HMAC-SHA256 signature exactness, filter rejections (`tickSize`, `minQty`, `minNotional`), Spot FIFO realized P&L, order cancel, withdrawal-permission block (`DISABLED`), Futures margin/positions/funding/commission sync, M18 `R17` missing-SL block, `R04` duplicate-order block, `R01` kill-switch block, protective SL/TP test orders, reconciliation `OK` and `DISCREPANCY` (`ORDER_MISSING_EXCHANGE`).
- Prior run `task-10865` (`test_m18_risk_engine.py`, `test_m19_execution.py`, `test_market_registry.py`): **all passed** (`8/8`; only failure was our own assertion expecting 3 instead of 4 orders after sync inserted `fut-777`, fixed and re-passed above).
- Frontend `npx tsc --noEmit && npm run build`: **`TSC_OK`**, **`BUILD_EXIT=0`**, **`26/26` static pages** (`task-10863`).

### Browser Verification (Host-Verified Screenshot: `final_step_13.png`)
- `/execution` rendered all 4 tabs (`MT5 DEMO Account`, `Binance Spot (Isolated)`, `Binance Futures (Isolated)`, `Provider Capability Matrix`) with zero HTTP `>= 400` responses and zero console errors.
- Spot & Futures panels display `DATA ONLY`, `NOT CONFIGURED`, DPAPI credential form with password inputs & withdrawal warning, and **never** show MT5's `$96,033.43` balance.
- `Provider Capability Matrix` renders all 4 providers accurately.

---

## 4. Remaining Limitations & Operator Steps

1. **Testnet/Live Exchange Keys Not Yet Supplied:** Both Binance adapters remain `DATA_ONLY` / `DISABLED` until you enter your own Binance Spot Testnet (`testnet.binance.vision`) or USD-M Futures Testnet (`testnet.binancefuture.com`) API keys in the encrypted DPAPI vault (or `.env`) and click **Verify**.
2. **Real-Money Authorization Locked:** Even after configuring Live keys, `real_trading_authorized` defaults to `False` and `POST /api/v1/exchange/{venue}/orders` defaults to `test_only=true` (zero-fill `/order/test`). Live withdrawal permissions cannot be verified without `/sapi/v1/account/apiRestrictions` returning `enableWithdrawals=false`.
3. **Spot vs Futures Protective Orders:** Spot uses `STOP_LOSS_LIMIT` / OCO (not `STOP_MARKET` / `TAKE_PROFIT_MARKET`); automated Spot OCO bracket placement is not yet wired. Futures supports `STOP_MARKET` and `TAKE_PROFIT_MARKET` `reduceOnly` protective orders.
4. **UI Polish (Minor):** At `1280×800`, the 7th KPI card (`Orders / Trades`) on the MT5 tab extends slightly right of the row, and the matrix row for `MetaTrader 5 (DEMO)` displays `Verified: NO` (because the optional `verified` key is omitted on the MT5 row dict; `DEMO EXECUTABLE` reflects live MT5 IPC connectivity).
5. **biquote.io Execution:** Permanently `DATA_ONLY` — biquote.io provides read-only market data and economic calendar endpoints only.
6. **Note on `.gitignore`:** `data/` (including `data/secrets/exchange_credentials.bin`) is already git-ignored.
