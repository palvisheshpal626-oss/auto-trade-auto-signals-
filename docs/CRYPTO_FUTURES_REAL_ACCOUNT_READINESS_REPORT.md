# Crypto Futures Real Account Readiness Report

**Generated UTC:** `2026-12-22T20:36:00Z`  
**Overall Verdict:** **`NOT_READY_FOR_LIVE`**  
**Evidence Sources:** `cf_final_evidence.json` (`readiness_gates`, post-fix `task-11678`), `task-11717` (post-SMC-fix restart check), `pytest` (`task-11713`: `22 passed`), and `BROWSER_HOST_FACTS` (`http://127.0.0.1:3000`).

## 1. All 15 Real-Account Readiness Gates (§20)

Post-universe-refresh empirical status (`task-11678`, `futures_adapter_capability = "DATA_ONLY"`, `live_trading_enabled = false`, `shadow_mode = true`):

| # | Readiness Gate | Status | Empirical Evidence |
|---|---|---|---|
| 1 | Reliable live market data | **`PASS`** | `WS=WS_LIVE`, `REST ok/fail=66/0`, `used_weight_1m=58/2400` (note: 1 transient WS reconnect in 30s self-recovered cleanly) |
| 2 | Correct Futures instrument mapping | **`PASS`** | `eligible_usdt_perp=517`, strictly excludes `259` `TRADIFI_PERPETUAL`, `141` `SETTLING`, `39` `USDC`, and delivery contracts |
| 3 | Strategy-specific out-of-sample validation | **`FAIL`** | **`0 / 50`** strategy-symbol-TF runs achieved `VALIDATED_OOS` (`40` `INSUFFICIENT_SAMPLE`, `10` `NOT_TESTED_NEEDS_DERIVATIVES`) |
| 4 | Realistic trading-cost modelling | **`PASS`** | VIP0 taker `10 bps` RT + dynamic spread slippage + 8h funding stress (`1.0x/1.5x/2.0x`) |
| 5 | Genuine forward-test outcomes | **`NOT_TESTED`** | `resolved_forward_trades=1` (minimum required: `>= 30`) |
| 6 | Positive net expectancy with adequate sample | **`NOT_TESTED`** | `expectancy_net_r=+2.3421R`, **`n=1`** (insufficient sample) |
| 7 | Acceptable drawdown | **`NOT_TESTED`** | `max_drawdown_r=0.0` (`n=1`; cannot evaluate drawdown risk from 1 trade) |
| 8 | Verified position sizing and margin calculations | **`PARTIAL`** | M18 R20 `stepSize`/`minQty`/`minNotional` unit-tested; live Binance Demo fill verification pending API keys |
| 9 | Verified liquidation-distance controls | **`NOT_TESTED`** | No live or Demo leveraged position opened yet |
| 10 | Broker-side protective orders | **`PARTIAL`** | `STOP_MARKET` / `TAKE_PROFIT_MARKET` (`reduceOnly`) implemented in `binance_futures_adapter.py`; live Demo trigger test pending API keys |
| 11 | Duplicate-order prevention | **`PASS`** | Unique SQLite `dedup_key` constraint + M18 R04 idempotency key |
| 12 | Account reconciliation | **`PARTIAL`** | `ExchangeExecutionOrchestrator` reconcile implemented; live Demo API keys not configured |
| 13 | Kill switch | **`PASS`** | Fixed attribute check (`IndependentRiskEngine.kill_switch`); M18 R01 kill switch wired across MT5 & Exchange venues |
| 14 | Restart and network-failure recovery | **`PASS`** | SQLite hydration verified across restarts (`16` analyses, `59` signals, `50` validations); WS self-reconnect verified (`reconnect_count=1`) |
| 15 | Independent safety audit & explicit user approval | **`NOT_READY`** | Live trading permanently locked (`live_trading_enabled=false`, `real_trading_authorized=false`) pending separate explicit user approval |

**Gate Tally (post-refresh `task-11678`):** `PASS = 6` · `PARTIAL = 3` · `FAIL = 1` · `NOT_TESTED / NOT_READY = 5`.  
*(Immediately post-restart before initial universe refresh in `task-11717`: `PASS = 4, PARTIAL = 4, FAIL = 1, NOT_TESTED/NOT_READY = 6`, failing closed until live `exchangeInfo` reloads.)*

## 2. Safety Rules Audit (§21)

- Real orders placed: **`0`** (`exch_orders = 0`)
- Live trading enabled: **`false`**
- Probability thresholds lowered: **No** (`calibration_status = "UNAVAILABLE"` below `30` resolved trades)
- M18 / M19 bypassed: **No**
- Martingale / revenge trading / leverage escalation / SL widening introduced: **No**
- Fabricated signals, prices, win rates, or erased historical losses: **No**
- Existing `MT5_DEMO` preserved: **Yes** (`mt5_synced_deals = 27`, `m19_trades = 16`, balance `\$96,033.43`)

## 3. Blockers Before Any Real-Account Consideration

1. **Statistical edge & sample size (Gates #3, #5, #6, #7):** Paginate historical `klines` across multi-year regimes (`>= 5,000–15,000` bars), archive live OI/funding/L2/aggTrade history for derivatives strategies, achieve `VALIDATED_OOS` across stress and parameter-sensitivity tests, and accumulate `>= 30` genuine resolved forward trades with positive net expectancy and bounded drawdown.
2. **Authenticated Binance Futures Demo lifecycle (Gates #8, #9, #10, #12):** Configure Demo keys (`https://demo-fapi.binance.com`), verify `DEMO_EXECUTABLE`, run real Demo order/SL/TP/partial-fill/fee/liquidation-distance/reconciliation tests, and fix `withdrawals_enabled=None` for `DEMO` environment reporting.
3. **Extended soak & latency hardening:** Run a multi-hour dual-WS soak test (confirm reconnect stability beyond 30s) and consider isolating `!markPrice@arr@1s` array parsing to trim intermittent `0.5–1.5s` API latency spikes.
4. **Independent safety audit & explicit user sign-off (Gate #15).**

## 4. Consolidated Final Project Verdict

- **IMPLEMENTED:** All 9 subsystems of the Crypto Futures Market Analysis & Signal Intelligence Engine (`data_engine`, `derivatives`, `analysis`, `strategies`, `signal_store`, `backtester`, `engine`, `crypto_futures_routes`, `crypto-futures` UI + `charts` derivatives strip + `DEMO` adapter + MOTI intents).
- **VERIFIED:** Dynamic 517-contract universe filtering; dual-WS + `WS_DEPTH20_TOB` + REST fallback (`0` REST failures); live 8-TF `BTCUSDT`/`ETHUSDT` analysis with zero-null indicators, Volume Profile, and SMC zones; DuckDB (`18,436` candles, `494` OI, `640` funding, `65` liquidations); SQLite (`8` cycles, `68` signals, `217` transitions, `50` validations); `1` real resolved shadow trade (`ZECUSDT +2.3421R`); `13/13` MOTI intents; `22/22` regression `pytest`; `0` console/HTTP `>= 400` browser errors; `demo-fapi.binance.com` public HTTP `200`; Gate #13 kill-switch fix; restart recovery; `MT5_DEMO` baseline intact (`27/16/0`).
- **PARTIALLY VERIFIED:** Multi-hour WS soak stability (30s tested with 1 self-recovered reconnect); 12-symbol WS cap vs 517 universe; `DEMO` adapter sizing/protective-order/reconcile code (unit-tested, awaiting Demo API keys); live forward test (`1/30` resolved trades); preliminary `CF_MOMENTUM` H1 runs (`11–12` OOS trades); 16-symbol `cf_symbol_analyses` rows pending next background refresh after `analysis.py` fix.
- **FAILED:** **Gate #3 (`0 / 50` `VALIDATED_OOS` strategy runs)** — no strategy currently demonstrates statistically validated OOS profitability after realistic costs.
- **NOT TESTED:** Authenticated Binance Futures Demo account/order/SL-TP/partial-fill/fee/liquidation-distance/reconciliation lifecycle; multi-year historical candle and derivatives-archive backtests; `>= 30` resolved forward shadow trades.
- **NOT READY FOR LIVE:** **Unambiguously `NOT_READY_FOR_LIVE`.** Live trading remains permanently disabled.
