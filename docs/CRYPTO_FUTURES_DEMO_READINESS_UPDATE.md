# Crypto Futures Demo Readiness Update

**Generated UTC:** `2026-12-23T05:27:00Z`  
**Demo Verdict:** **`NOT_READY_FOR_DEMO`**  
**Live Verdict:** **`NOT_READY_FOR_LIVE`**  
**Flags Enforced:** `shadow_mode = true` · `live_trading_enabled = false` · `real_trading_authorized = false` · `adapter_capability = DATA_ONLY` · `exch_orders = 0`

## 1. Separated Demo vs Live Verdicts

`engine.py` and `GET /api/v1/crypto-futures/demo-readiness` now explicitly separate `demo_verdict` from `verdict` (`NOT_READY_FOR_LIVE`):
- `demo_ready = (adapter_capability == "DEMO_EXECUTABLE") and (len(validated_oos) > 0)`
- **Current Demo Blockers (2 independent hard blockers):**
  1. **Execution adapter is `DATA_ONLY`** — no Binance Futures Demo API keys (`https://demo-fapi.binance.com`) are configured in the DPAPI vault.
  2. **`0 / 50` strategy runs pass tightened `VALIDATED_OOS`** (positive 3-fold WF + 1.5x stress + `DD <= 10.0R`).

## 2. §13 Demo Checklist Status

| Check | Status | Evidence |
|---|---|---|
| Official Demo REST (`https://demo-fapi.binance.com`) public reachability | **`VERIFIED`** | Dec 22 probe: `/ping`, `/time`, `/exchangeInfo` HTTP `200` (`528` Demo USDT perps vs `517` prod) |
| Symbol filters / precision / `minNotional` parsing | **`VERIFIED`** (public + unit test) | `test_hmac_signing_and_binance_filter_validation` (`28/28` suite) |
| `LIVE` safety lock & M18/M19 mandatory gating | **`VERIFIED`** (unit test) | `test_demo_fapi_url_and_live_safety_lock`, `exch_orders = 0` |
| M18 R20 sizing/notional + `STOP_MARKET`/`TAKE_PROFIT_MARKET` + reconciliation code | **`PARTIALLY VERIFIED`** | Implemented & unit-tested; no real Demo exchange round-trip yet |
| Demo `withdrawals_enabled` reporting quirk | **Minor Open Issue** | `binance_futures_adapter.py:193-195` returns `None` for `DEMO` (returns `False` only for `TESTNET`); does not weaken `LIVE` lock |
| Authenticated Demo account connection, balance, available margin, position mode, leverage | **`NOT TESTED`** | Demo API keys not configured |
| Demo order validation, status, partial fills, broker-side SL/TP triggers, fees, liquidation distance, reconciliation, restart recovery | **`NOT TESTED`** | Demo API keys not configured |

## 3. Final Verdict

- **IMPLEMENTED:** Separate `demo_verdict` / `demo_blockers`, `ExchangeEnvironment.DEMO` routing, DPAPI vault, M18/M19 mandatory gate.
- **VERIFIED:** `demo-fapi.binance.com` public reachability, safety locks (`exch_orders=0`, `live_trading_enabled=false`), `MOTI CF_DEMO_READINESS`.
- **PARTIALLY VERIFIED:** Adapter sizing/SL-TP/reconcile logic (unit-tested only).
- **FAILED:** Strategy OOS prerequisite (`0/50` under tightened WF gate).
- **NOT TESTED:** All authenticated Binance Futures Demo account and order-lifecycle tests (awaiting Demo keys).
- **NOT READY FOR DEMO / NOT READY FOR LIVE:** Both explicitly blocked.
