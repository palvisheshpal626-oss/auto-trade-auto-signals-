# Final Continuous Runtime & Research Acceptance

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Baseline commit:** `7a3bb42`
- **Scope:** Live scheduled-task reconciliation (all 5 services running), prediction/cycle/pending-entry reconciliation, single persistent uninterrupted WebSocket refactor (`run_ws_persistent`), isolated Python 3.11.17 `quant_worker.py` functional workloads on real DuckDB H1 data, and regression verification. No Phase 61 created.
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

## 1. Live Scheduled Task & Running Process Tree

`AITradingTerminal_ShadowSupervisor` is **`Running`** (verified untouched, zero restarts performed by us):

- **Supervisor:** launcher shim `PID=9936` → real Python **`PID=15712`** (`shadow_supervisor.py`, started `26-12-2026 17:56:52`).
- **WebSocket Monitor:** launcher shim `PID=16940` → real Python **`PID=17108`** (`shadow_ws_monitor.py --continuous --cycle-sec 15`).
- **Prediction Worker:** launcher shim `PID=17016` → real Python **`PID=17144`** (`shadow_live_worker.py --interval-sec 300`).
- **Task metadata:** `State: Running`, `LastRunTime: 26-12-2026 17:58:32`, `LastTaskResult: 2147946720` (`SCHED_S_TASK_RUNNING` / queued overlap ignored via `MultipleInstances IgnoreNew`).
- **All 5 services populated & active in `shadow_service_health`:**
  - `shadow_prediction_worker` (`PID=17016`, `RUNNING`, `SUPERVISED`)
  - `economic_settlement_worker` (`PID=17016`, `RUNNING`, `COUPLED_WITH_WORKER`)
  - `live_ws_monitor` (`PID=17108`, `HEALTHY`, `CONNECTED`)
  - `paper_execution_monitor` (`PID=17108`, `HEALTHY`, `ACTIVE_VIRTUAL_ONLY`)
  - `market_archive_writer` (`PID=17108`, `HEALTHY`, `ZSTD_PARQUET_BATCHED_OK`)

## 2. Heartbeat, Cycle 15 & Pending-Entry Reconciliation

- **Missing cycle 15 & 5-hour gap:**
  - `heartbeat_id=14` (`cycle=14`, `07:18:28Z`, `PID=13684`)
  - `heartbeat_id=15` (`cycle=16`, `12:22:04Z`, `PID=13684`) — 5-hour gap reflects system sleep/pause between sessions; cycle `15` was skipped by the worker's counter.
  - `heartbeat_id=16` (`cycle=17`, `12:25:16Z`, `PID=29928`)
  - `heartbeat_id=17` (`cycle=18`, `12:27:29Z`, **`PID=17144`**)
- **`6` pending position rows vs `4` account-level pending entries:**
  - **Resolved.** The `4` count was stale from the `07:19:00Z` reconciliation before `cycle 16` (`12:22:03Z`) added 2 new `ENTRY_PENDING` rows. Live `virt-100usdt` now accurately shows **`pending_entries_count = 6`** and **`open_positions_count = 1`** (`7` total rows in `shadow_paper_positions`).
- **Live predictions preserved:** **`14`** total (`PENDING_MATURITY`).

## 3. Live `virt-100usdt` Performance (`C01` LONG `ETHUSDT` @ `1558.97`)

Latest live mark-to-market (`shadow_ws_status id=12`, `12:29:10Z`, `ETHUSDT` bid **`1573.15`** / ask `1573.16`):

- **`floating_pnl_usdt`:** **`+0.415416 USDT`** (net after `0.024164` entry fee!)
  - Progression: `-0.079964` (`1557.17`) → `-0.011764` (`1559.37`) → `-0.001224` (`1559.71`) → **`+0.415416`** (`1573.15`).
- **`current_equity_usdt`:** **`100.415416 USDT`**
- **`used_margin_usdt`:** `48.32807` | **`free_margin_usdt`:** `52.087346`
- **`reserved_risk_usdt`:** `0.999753` (unchanged cost-inclusive row) | **`max_drawdown_usdt`:** `0.079964`
- **`open_positions_count`:** `1` | **`pending_entries_count`:** `6` | **`closed_positions_count`:** `0`
- **`broker_pnl_delta`:** `0.0`

## 4. Persistent Single-Connection WebSocket Refactor (`run_ws_persistent`)

Previously, `--continuous --cycle-sec 15` called `asyncio.run(run_ws(15))` in a loop, disconnecting every 15 seconds.

Refactored [shadow_ws_monitor.py](file:///E:/AI%20tool%20for%20tr/scripts/shadow_ws_monitor.py) with **`run_ws_persistent()`** so **ONE uninterrupted `websockets.connect(WS_URL)` connection stays open** while archive flushing, REST mark/funding refresh, health heartbeats, and account reconciliation run on an internal timer (`--cycle-sec`).

**Verified live across multiple flushes (`--continuous --cycle-sec 4 --max-runtime-sec 10 --no-paper-exec`):**

- Flush 1: `{"connection_uptime_sec": 4.01, "reconnect_count": 0, "max_gap_sec": 0.218, "raw_events": 514, "persisted_events": 514, "trade_events": 22, "eth_bid": 1573.02}`
- Flush 2: `{"connection_uptime_sec": 10.0, "reconnect_count": 0, "max_gap_sec": 2.754, "raw_events": 1570, "persisted_events": 1570, "trade_events": 80, "eth_bid": 1573.02}`

(`reconnect_count = 0`, uninterrupted uptime, `100%` event completeness.)

Note: the currently running scheduled-task WS child (`PID=17108`) is still running the pre-refactor script until the next natural task restart so we did not disrupt active monitoring.

## 5. Isolated Python 3.11.17 Research Workload Verification

Executed [quant_worker.py](file:///E:/AI%20tool%20for%20tr/research_envs/quant_worker.py) inside isolated `E:\AI tool for tr\research_envs\fincept\Scripts\python.exe` (Python **`3.11.17`**, **`numpy 2.4.6`**, **`pandas 3.1.2`**, `catboost 1.2.10`, `pyportfolioopt 1.6.0`, `ruptures v1.1.10`) using **real DuckDB H1 `BTCUSDT`/`ETHUSDT` candle data** (`119` return observations):

| Workload | Exit Code | Key Output |
|---|---:|---|
| `health` | `0` | `python: 3.11.17`, `numpy: 2.4.6`, `pandas: 3.1.2`, `catboost: 1.2.10`, `pyportfolioopt: 1.6.0`, `ruptures: v1.1.10` |
| `portfolio_hrp` | `0` | `hrp_weights: {BTCUSDT: 0.518597, ETHUSDT: 0.481403}`, `minvol_weights: {BTCUSDT: 0.58805, ETHUSDT: 0.41195}`, `annualized_vol_est: 0.6413` |
| `ruptures_changepoint` | `0` | `window_bars: 119`, `changepoints: []`, `recent_transition_detected: false`, `causal_only: true` |

## 6. Regression Verification

- Deterministic pytest suites: **`SUITE_COUNT=39`**, **`197 passed in 11.05s`**.

## 7. Remaining Mandatory Blockers

- **Long-horizon prospective checkpoints:** 15-min / 1-hr / 6-hr / 24-hr / 72-hr / 7-day / 30-day observations and independent closed economic settlements (`PENDING_MATURITY`, `closed_positions_count = 0`) require real elapsed market time.
- **Probability calibration:** No independently validated calibrated probability surface yet.
- **External Binance WS `@aggTrade`/`@markPrice@1s`:** Endpoint emits `0` frames; monitor uses live `@bookTicker` + `@trade` + REST `/fapi/v1/premiumIndex`.
- **Remaining isolated research integrations:** Full end-to-end `Qlib`, `RD-Agent`, `PySR`/Julia, and `VectorBT` workloads in isolated venvs remain open.
- **Desktop & MOTI hardware checks:** Installed Electron UI visual verification and physical microphone/speaker audio verification remain open.
- **External reviews:** Independent human review and India regulatory/legal review remain open.
