# Final Quantitative Research & Economic Validation Report

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Baseline commit:** `76ac282`
- **Scope:** Root-cause diagnosis of `Insufficient system resources` / paging-file errors, live runtime & `C01` verification without disrupting running PIDs, causal multi-TF DuckDB backtest (`20 bps` RT cost), isolated Python `3.11.17` component status matrix, and regression verification. No Phase 61 created.
- **GitHub safety:** Do NOT push while the remote repository remains `PUBLIC`.

## Immutable Safety Lock

- `shadow_mode = true`
- `live_trading_enabled = false`
- `real_trading_authorized = false`
- `auto_promotion_applied = false`
- `adapter_capability = DATA_ONLY`
- `min_reward_risk = 1.80`
- `execution_allowed = false`

## Honest Economic Status

- **Acceptance level:** `LEVEL 2: SHADOW_RESEARCH_SIGNALS`
- **Model status:** `NO_VALIDATED_CHAMPION` / `NO_VALIDATED_ECONOMIC_EDGE`
- **Manual signal:** `WAIT` (`MANUAL_SIGNAL_NOT_READY`)

## 1. Root Cause of `Insufficient system resources` / Paging-File Error

Direct Windows measurements (`Win32_OperatingSystem`, `Win32_PageFileUsage`, `Win32_LogicalDisk`):

| Metric | Measured Value |
|---|---:|
| Physical RAM total (`TotalVisibleMemorySize`) | **`15,599.4 MB`** |
| Physical RAM free (`FreePhysicalMemory`) | `5,955.0 MB` (`61.8%` used) |
| **Virtual commit total (`TotalVirtualMemorySize`)** | **`15,599.4 MB`** (**0 MB pagefile!**) |
| **Virtual commit free (`FreeVirtualMemory`)** | **`2,239.3 MB`** |
| Pagefile (`Win32_PageFileUsage`) | **None configured / empty** |
| Disk `C:` free / total | `105.31 GB` / `345.01 GB` |
| Disk `E:` free / total | `36.88 GB` / `130.94 GB` |

**Verified root cause:** Windows has **no active pagefile**, pinning the system-wide commit limit at physical RAM (`15.6 GB`) with only **`2.24 GB`** free commit headroom. Launching heavy native ML/Julia builds or concurrent pytest workers hits that hard commit ceiling.

**Recommended operator fix (Windows System Properties → Performance → Virtual Memory):** enable a system-managed pagefile on `C:` (105 GB free) so heavy research builds do not threaten the live shadow workers.

**Live shadow runtime footprint (lean & healthy):**

| Process | PID | Working Set | Private Memory | Handles | Threads |
|---|---:|---:|---:|---:|---:|
| `shadow_live_worker.py` | `17144` | `14.8 MB` | `351.0 MB` | `573` | `16` |
| `shadow_ws_monitor.py` | `17108` | `33.6 MB` | `89.3 MB` | `231` | `4` |
| `shadow_supervisor.py` | `15712` | `0.9 MB` | `9.7 MB` | `119` | `1` |

## 2. Live Runtime & `C01` Virtual Position

Preserved live task `AITradingTerminal_ShadowSupervisor` (`State: Running`) untouched:

- **Latest heartbeat:** `heartbeat_id=18` (`cycle=19`, `2026-12-26T12:32:32.650554+00:00`, `PID=17144`, `ALIVE_CONTINUOUS`).
- **Latest WS snapshot:** `shadow_ws_status id=25` (`12:33:53.336611Z`, `raw=3735`, `parsed=3735`, `persisted=3735`, `book_ticker=3480`, `trade=255`, `agg_trade=0`, `ETHUSDT` bid `1572.47` / ask `1572.48`).
- **`C01` (`lvb-C01-ETHUSDT-H1-1798261200000`):** `POSITION_OPEN` @ `1558.97` (`qty=0.031`, SL `1528.8784`, TP1 `1622.4832`, net RR `1.9574`, reserved economic risk `0.999753 USDT`).
- **`virt-100usdt`:** `current_equity_usdt = 100.394336`, **`floating_pnl_usdt = +0.394336`**, `fees_paid_usdt = 0.024164`, `used_margin_usdt = 48.32807`, `free_margin_usdt = 52.066266`, `max_drawdown_usdt = 0.079964`, `open = 1`, `pending = 6`, `closed = 0`, `broker_pnl_delta = 0.0`.
- **Predictions:** `14` total (`PENDING_MATURITY`).

Note: `PID=17108` started at `17:57:04` (prior to commit `76ac282` adding `run_ws_persistent()`); it was left running intentionally to avoid interrupting active monitoring without an operator-scheduled task restart.

## 3. Causal Multi-TF Backtest on DuckDB `cf_candles` (`20 bps` RT Cost)

Executed causal `SMA(20)/SMA(50)` trend baseline with `20 bps` round-trip cost per flip on real DuckDB candles (`BTCUSDT`, `ETHUSDT`, `SOLUSDT` × `H1`, `H4`, `D1`):

| Symbol | TF | Bars | Trades | Win Rate | Net Return |
|---|---|---:|---:|---:|---:|
| `BTCUSDT` | `H1` | `15,054` | `339` | `31.56%` | `-29.20%` |
| `BTCUSDT` | `H4` | `5,216` | `121` | `40.50%` | **`+60.50%`** |
| `BTCUSDT` | `D1` | `1,502` | `33` | `45.45%` | **`+27.91%`** |
| `ETHUSDT` | `H1` | `15,054` | `341` | `30.79%` | `-71.27%` |
| `ETHUSDT` | `H4` | `5,216` | `122` | `33.61%` | `-50.16%` |
| `ETHUSDT` | `D1` | `1,502` | `28` | `46.43%` | **`+82.99%`** |
| `SOLUSDT` | `H1` | `15,009` | `339` | `34.22%` | `-74.55%` |
| `SOLUSDT` | `H4` | `5,204` | `111` | `38.74%` | `+6.53%` |
| `SOLUSDT` | `D1` | `1,500` | `32` | `21.88%` | `-80.73%` |

Consistent with prior findings: raw H1 crossover strategies are severely eroded by `20 bps` round-trip costs/whipsaws, while higher-timeframe (`H4`/`D1`) BTC/ETH trend capture is exploratory positive (NOT yet independently validated for live execution).

## 4. Component Classification Matrix

| Component | Classification | Evidence / Exact Blocker |
|---|---|---|
| Live task, supervisor & worker (`PID=15712`/`17144`) | `FUNCTIONALLY_INTEGRATED` | `Running`, `heartbeat_id=18` (`cycle=19`), `39/39` suites green |
| `run_ws_persistent()` single-connection WS | `PARTIALLY_INTEGRATED` | Committed & verified (`reconnect_count=0`, `1570/1570` persisted); live `PID=17108` still on pre-`76ac282` process until next natural restart |
| `research_envs/fincept` (`py3.11.17`, `catboost`, `pypfopt`, `ruptures`, `numpy 2.4.6`) | `FUNCTIONALLY_INTEGRATED` | Executed real DuckDB H1 `portfolio_hrp` & `ruptures_changepoint` (`RC=0`); note `pip` module absent in uv venv (`uv pip` required for future checks) |
| `backend/.venv` (`vectorbt`, `nautilus_trader`, `hftbacktest`, `cryptofeed`, `ccxt`, `trafilatura`, `htmldate`) | `PARTIALLY_INTEGRATED` | Installed in `backend/.venv`; `pip check` conflicts preserved (`numpy 2.2.6` vs `vectorbt>=2.4.6`; `charset_normalizer 3.4.7` vs `htmldate`/`trafilatura>=3.5.2/3.5.3`) |
| `qlib`, `rdagent`, `pysr` + Julia | `BLOCKED_EXTERNAL_DEPENDENCY` | Not installed; blocked safely pending Windows pagefile enablement (`2.24 GB` free commit headroom) + external LLM requirement for RD-Agent |
| Binance WS `@aggTrade` & `@markPrice@1s` | `BLOCKED_EXTERNAL_DEPENDENCY` | Endpoint emits `0` frames; `@bookTicker` + `@trade` + REST `/fapi/v1/premiumIndex` operational |
| Prospective outcomes & probability calibration | `PENDING_REAL_ELAPSED_TIME` | `14` predictions & `C01` open (`+0.394336 USDT` unrealized); `0` closed settlements |
| Electron visual rendering & MOTI physical mic/speaker | `OPERATOR_VERIFICATION_REQUIRED` | Cannot verify physical audio/rendered UI headlessly |
| Independent human & India regulatory/legal review | `OPERATOR_VERIFICATION_REQUIRED` | External human reviews required before live capital use |

## 5. Regression Verification

- Deterministic pytest suites: **`SUITE_COUNT=39`**, **`197 passed in 3.89s`**.
