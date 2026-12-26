# Permanent Runtime Stability & Live Market Validation

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Baseline commit:** `ed22112`
- **Scope:** Diagnosis of initial `rc=1` exits, live scheduled-task state inspection without killing running `PID=13684`, continuous WebSocket daemon (`--continuous` mode with exponential reconnect backoff and child log capture), configurable conservative uncertainty buffer, and regression verification. No Phase 61 created.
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

## 1. Live Scheduled Task & Running Worker Inspection

Inspected `AITradingTerminal_ShadowSupervisor` **without** unregistering, recreating, or killing `PID=13684`:

- **Task state:** `Ready` (`LastRunTime: 26-12-2026 12:43:06`, `LastTaskResult: 3221225786` / `STATUS_CONTROL_C_EXIT` `0xC000013A` — supervisor `PID=22820` exited, while its spawned worker **remained alive**!).
- **Live surviving worker:** launcher shim `PID=22604` → real Python worker **`PID=13684`** (`shadow_live_worker.py --interval-sec 300`).
- **Completed live heartbeats under `PID=13684`:**
  - `heartbeat_id=13` (`cycle=13`) at `2026-12-26T07:13:24.829859+00:00`
  - `heartbeat_id=14` (`cycle=14`) at `2026-12-26T07:18:28.559649+00:00`
  - `heartbeat_id=15` (`cycle=16`) at `2026-12-26T12:22:04.809868+00:00` (**3+ genuine cycles verified!**)
- **Live predictions accumulated:** **`14`** total (`PENDING_MATURITY`), including 4 new H1 predictions on `candle_open_ms=1798282800000` (`close_price = 1572.97`, `C01=0.54351`, `C02=0.53496`, `C05=0.53313`, `C06=0.50631`).

## 2. Diagnosis of Two Initial `rc=1` Worker Exits

In `data/logs/shadow_supervisor.log`:
- `07:13:07` — `SUP_PID=22820` spawned `ws_pid=20404` and `worker_pid=5288` simultaneously → `5288` exited `rc=1` after `2.33s`.
- `07:13:11` — respawned `ws_pid=6784` and `worker_pid=6292` simultaneously → `6292` exited `rc=1` after `1.92s`.
- `07:13:17` — respawned `ws_pid=5280` and `worker_pid=22604` (real `PID=13684`) → **survived and completed cycles 13, 14, and 16**.

**Findings & repairs:**
- Prior `shadow_supervisor.py` discarded child stdout/stderr, so the exact traceback of `5288`/`6292` was not logged. Updated [shadow_supervisor.py](file:///E:/AI%20tool%20for%20tr/scripts/shadow_supervisor.py) to redirect child stdout/stderr to `data/logs/shadow_worker.log` and `data/logs/shadow_ws.log` and added SQLite `busy_timeout=15000` (WAL contention during simultaneous startup is the primary suspect).

## 3. Continuous WebSocket Daemon (`--continuous` Mode)

**Root cause of missing `shadow_ws_monitor.py` in process list:** the earlier invocation used `--duration-sec 8`, which exited after 8 seconds and left monitoring gaps during 300-second worker sleeps.

**Repairs in** [shadow_ws_monitor.py](file:///E:/AI%20tool%20for%20tr/scripts/shadow_ws_monitor.py) & [shadow_supervisor.py](file:///E:/AI%20tool%20for%20tr/scripts/shadow_supervisor.py):
- Added `--continuous`, `--cycle-sec 15`, `--max-runtime-sec`, `PRAGMA busy_timeout=15000`, `PRAGMA journal_mode=WAL`, `data/shadow_ws_monitor.pid` tracking, and bounded exponential reconnect backoff (`2s` → `60s`).
- Added `SHADOW_UNCERTAINTY_BUFFER_BPS` (default `2.0 bps`) env configuration for future research sizing without rewriting historical `C01` accounting.
- Updated `shadow_supervisor.py` to launch `shadow_ws_monitor.py --continuous --cycle-sec 15` independently alongside `shadow_live_worker.py`.
- **Live continuous mode verification (`--continuous --cycle-sec 5 --max-runtime-sec 12`):**
  - `{"cycle": 1, "raw_events": 556, "persisted_events": 556, "trade_events": 68, "eth_bid": 1559.71}`
  - `shadow_ws_status id=6`: `raw=556`, `parsed=556`, `persisted=556` (`100%` completeness, `book_ticker=488`, `trade=68`, `agg_trade=0`).

## 4. Preserved Paper Positions & Live Virtual Account

- `shadow_paper_positions`: **`7`** rows (`C01` open @ `1558.97` + `6` `ENTRY_PENDING` across `C01`, `C02`, `C05`), all `MANUAL_SIGNAL_NOT_READY`, `broker_pnl_delta = 0.0`.
- `virt-100usdt` live mark-to-market progression (entry `1558.97`, entry fee `0.024164`, exit bid `1559.71`):
  - `floating_pnl_usdt`: `-0.079964` (`bid=1557.17`) → `-0.011764` (`bid=1559.37`) → **`-0.001224 USDT`** (`bid=1559.71`)
  - `current_equity_usdt`: **`99.998776`**
  - `used_margin_usdt`: `48.32807` | `free_margin_usdt`: `51.670706` | `reserved_risk_usdt`: `0.999753` (unchanged historical cost-inclusive row)
  - `max_drawdown_usdt`: `0.079964` | `open_positions_count`: `1` | `pending_entries_count`: `4` | `closed_positions_count`: `0` | `broker_pnl_delta`: `0.0`

## 5. Regression Verification

- Deterministic pytest suites: **`SUITE_COUNT=39`**, **`197 passed in 4.24s`**.
- `shadow_service_health`: all `5` services populated (`economic_settlement_worker`, `live_ws_monitor`, `market_archive_writer`, `paper_execution_monitor`, `shadow_prediction_worker`).

## 6. Remaining Mandatory Blockers

- **Supervisor restart:** Live worker `PID=13684` is healthy, but `shadow_supervisor.py` (`PID=22820`) exited with `0xC000013A`. Running `Start-ScheduledTask -TaskName "AITradingTerminal_ShadowSupervisor"` when ready will start the updated supervisor with continuous WS + child log capture.
- **External Binance WS `@aggTrade`/`@markPrice@1s`:** Endpoint emits `0` frames; monitor streams live `@bookTicker` + `@trade` + REST `/fapi/v1/premiumIndex`.
- **Prospective maturity (`PENDING_MATURITY`):** `14` live predictions and `C01` open position have zero closed settlements yet; no validated probability calibration.
- **Isolated research environments:** Full end-to-end `Qlib`, `RD-Agent`, `PySR`/Julia, and `VectorBT` isolated Python 3.11 runs remain pending.
- **Desktop & MOTI hardware checks:** Installed Electron UI visual verification and physical mic/speaker audio verification remain open.
- **External reviews:** Independent human review and India regulatory/legal review remain open.
