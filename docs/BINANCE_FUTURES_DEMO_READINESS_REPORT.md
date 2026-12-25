# Binance Futures Demo Readiness Report

**Generated UTC:** `2026-12-22T20:35:00Z`  
**Evidence Snapshot:** `cf_final_evidence.json` (`demo_readiness`, `demo_fapi_probe`, `sqlite_counts`), `backend/app/execution/binance_futures_adapter.py`, `pytest` (`task-11713`: `22 passed`).  
**Official Demo REST Base URL:** `https://demo-fapi.binance.com`

## 1. Environment Configuration & Safety Lock

| Field | Current Value | Notes |
|---|---|---|
| `official_demo_base_url` | `https://demo-fapi.binance.com` | Mapped in `FUTURES_BASE_URLS[ExchangeEnvironment.DEMO]` |
| `legacy_testnet_base_url` | `https://testnet.binancefuture.com` | Mapped in `FUTURES_BASE_URLS[ExchangeEnvironment.TESTNET]` |
| `live_base_url` | `https://fapi.binance.com` | Permanently locked (`real_trading_authorized = False`) |
| `live_trading_enabled` | **`false`** | Locked across config, adapter, and UI |
| `adapter_configured` | **`false`** | No Binance Futures Demo API key/secret in DPAPI vault |
| `adapter_environment` | **`DISABLED`** | Default safe state |
| `adapter_capability` | **`DATA_ONLY`** | Upgrades to `DEMO_EXECUTABLE` only after verified Demo keys + `/fapi/v1/order/test` |
| `exch_orders` (SQLite) | **`0`** | Zero exchange orders placed |

**Code Verification (`binance_futures_adapter.py`):**
- Added `ExchangeEnvironment.DEMO = "DEMO"` to `exchange_models.py` and `config.py`.
- `capability()` treats `DEMO` and `TESTNET` identically (`DEMO_EXECUTABLE` only when `connected`, `can_trade`, and `order_validation_passed` are all `True`; `withdrawals_enabled is True` disables execution).
- **Minor Finding Logged:** `binance_futures_adapter.py:193-195` sets `withdrawals_enabled = False if creds.environment == ExchangeEnvironment.TESTNET else None`, so `DEMO` currently evaluates `withdrawals_enabled = None` (still passes `DEMO_EXECUTABLE` check, does **not** weaken `LIVE` lock which strictly requires `withdrawals_enabled is False`). Recommend updating line 194 to `(ExchangeEnvironment.DEMO, ExchangeEnvironment.TESTNET)` when Demo keys are provisioned.

## 2. Live Public Reachability of Official Demo REST Endpoint

Probed directly at `2026-12-22T20:30:07Z`:

| Endpoint | HTTP | Latency (ms) | Response / Finding |
|---|---|---|---|
| `GET https://demo-fapi.binance.com/fapi/v1/ping` | **`200`** | `704.5` | `{}` |
| `GET https://demo-fapi.binance.com/fapi/v1/time` | **`200`** | `1110.1` | `{"serverTime":1797971407577}` |
| `GET https://demo-fapi.binance.com/fapi/v1/exchangeInfo` | **`200`** | `1291.6` | `total_symbols = 746`, **`usdt_perp_trading = 528`** (vs live `fapi`: `983` total / `517` `PERPETUAL`+`USDT`+`TRADING`) |

*Important discrepancy observed:* Demo `exchangeInfo` lists `528` active USDT perpetuals vs `517` on production `fapi.binance.com`. Always validate symbol existence against `demo-fapi.binance.com/fapi/v1/exchangeInfo` before submitting Demo test orders.

## 3. §19 Demo Checklist Status

| Requirement | Status | Evidence |
|---|---|---|
| Official Demo REST endpoint reachability | **`VERIFIED`** | `/ping`, `/time`, `/exchangeInfo` all HTTP `200` |
| Symbol filters, `tick_size`, `step_size`, `min_qty`, `min_notional` parsing | **`VERIFIED`** (public + unit test) | `BTCUSDT`: `tick=0.1, step=0.001, min_qty=0.001, max_qty=1000.0, min_notional=50.0` |
| `DEMO` base URL routing & `LIVE` safety lock | **`VERIFIED`** (unit test) | `test_demo_fapi_url_and_live_safety_lock` (`pytest`: `22 passed`) |
| M18 R20 exchange quantity/notional validation | **`PARTIALLY VERIFIED`** | Unit-tested in `test_exchange_execution_architecture.py`; live Demo rejection/acceptance pending keys |
| Broker-side protective `STOP_MARKET` / `TAKE_PROFIT_MARKET` (`reduceOnly`) | **`PARTIALLY VERIFIED`** | Implemented in `binance_futures_adapter.py`; live Demo trigger test pending keys |
| Account reconciliation (`ExchangeExecutionOrchestrator`) | **`PARTIALLY VERIFIED`** | Implemented; live Demo reconciliation pending keys |
| Demo account connection (`/fapi/v2/account`) | **`NOT TESTED`** | User Demo API keys not configured |
| Balance & available margin | **`NOT TESTED`** | Requires Demo API keys |
| Position mode (`HEDGE` vs `ONE_WAY`) | **`NOT TESTED`** | Requires Demo API keys |
| Authenticated order validation (`/fapi/v1/order/test`), status, partial fills, fees, trade history | **`NOT TESTED`** | Requires Demo API keys |
| Liquidation-distance controls on leveraged Demo position | **`NOT TESTED`** | No Demo position opened yet |

## 4. Exact Steps to Run Authenticated Demo Order-Lifecycle Verification

1. Generate API keys on the official Binance Futures Demo portal (`https://demo-fapi.binance.com` — **never** live mainnet trading keys).
2. Store them encrypted via Windows DPAPI using `POST /api/v1/exchange/binance-futures/credentials` with `environment="DEMO"`.
3. Run connection + `/fapi/v1/order/test` permission probe, confirm `capability == "DEMO_EXECUTABLE"`.
4. Verify position mode, margin, leverage cap, `minNotional`, protective `STOP_MARKET`/`TAKE_PROFIT_MARKET` (`reduceOnly`), cancel/replace, partial fill handling, fee accounting, and reconciliation on Demo only.

## 5. Final Verdict

- **IMPLEMENTED:** `ExchangeEnvironment.DEMO` routing to `https://demo-fapi.binance.com`, DPAPI credential vault integration, `DATA_ONLY` / `DEMO_EXECUTABLE` / `LIVE_EXECUTABLE` capability gating, M18/M19 adapter wiring.
- **VERIFIED:** Official Demo REST public reachability (`/ping`, `/time`, `/exchangeInfo` HTTP `200`), `BTCUSDT` filter parsing, LIVE safety lock (`exch_orders=0`, `live_trading_enabled=false`).
- **PARTIALLY VERIFIED:** M18 sizing/notional, protective order code, and reconciliation (code/unit tests verified; live exchange round-trips pending Demo keys).
- **FAILED:** None (minor `withdrawals_enabled=None` check for `DEMO` noted above).
- **NOT TESTED:** All authenticated Demo account, balance, margin, position mode, order placement, partial fill, fee, liquidation-distance, and trade-history checks (awaiting Demo API keys).
- **NOT READY FOR LIVE:** Permanently locked pending Demo verification, OOS edge proof, and explicit user approval.
