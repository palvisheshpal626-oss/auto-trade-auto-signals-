# Permanent Autonomous Runtime Acceptance

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Base commit:** `5b1159e`
- **Scope:** Permanent local Windows worker supervision, live Binance USD-M WebSocket monitor verification, duplicate-supervisor prevention, child-kill auto-restart recovery, and deterministic regression verification. No Phase 61 created.
- **GitHub remote safety:** Do NOT push while the remote repository remains `PUBLIC`.

## Immutable Safety Lock

- `shadow_mode = true`
- `live_trading_enabled = false`
- `real_trading_authorized = false`
- `auto_promotion_applied = false`
- `adapter_capability = DATA_ONLY`
- `min_reward_risk = 1.80`
- `execution_allowed = false`

## Current Economic Readiness Status

- **Acceptance level:** `LEVEL 2: SHADOW_RESEARCH_SIGNALS`
- **Model status:** `NO_VALIDATED_CHAMPION` / `NO_VALIDATED_ECONOMIC_EDGE`
- **Manual signal:** `WAIT` (`MANUAL_SIGNAL_NOT_READY`)

## New Runtime Components

1. [shadow_supervisor.py](file:///E:/AI%20tool%20for%20tr/scripts/shadow_supervisor.py)
   - Supervises `scripts/shadow_live_worker.py --interval-sec 300` with `CREATE_NO_WINDOW`.
   - Uses Win32 `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` + `GetExitCodeProcess` (`STILL_ACTIVE == 259`) instead of `os.kill(pid, 0)` for reliable Windows liveness detection.
   - Prevents duplicate supervisors via `data/shadow_supervisor.pid` and cleans stale PID files.
   - Applies bounded restart backoff (`2s` doubling up to `60s`, resetting to `2s` after `>60s` uptime).
   - Writes structured UTC logs to `data/logs/shadow_supervisor.log`.
2. [shadow_ws_monitor.py](file:///E:/AI%20tool%20for%20tr/scripts/shadow_ws_monitor.py)
   - Connects read-only to Binance USD-M combined stream (`ethusdt@bookTicker/btcusdt@bookTicker/ethusdt@aggTrade/btcusdt@aggTrade`).
   - Persists snapshots to SQLite table `shadow_ws_status`.
3. [register_shadow_worker_task.ps1](file:///E:/AI%20tool%20for%20tr/scripts/register_shadow_worker_task.ps1)
   - Optional user-level Windows Task Scheduler `AtLogOn` installer (`AITradingTerminal_ShadowSupervisor`, no admin rights required) so supervision runs permanently outside any terminal or agent harness session.

## Verified Evidence

### 1. Live Binance USD-M WebSocket Stream (`shadow_ws_monitor.py --duration-sec 6`)

Persisted to SQLite `shadow_ws_status` (row count: `1`):

| Metric | Measured Value |
|---|---:|
| `book_ticker_events` | `3309` |
| `agg_trade_events` | `0` |
| `eth_best_bid` / `eth_best_ask` | `1557.21` / `1557.22` |
| `btc_best_bid` / `btc_best_ask` | `48931.6` / `48931.7` |
| `duration_sec` | `16.01` |
| `recorded_at_utc` | `2026-12-26T06:50:11.140596+00:00` |

Note: `agg_trade_events` was `0` during this combined-stream sample window and is reported honestly as not received in that run. `duration_sec` was `16.01` (longer than `--duration-sec 6` due to connection/loop timing).

### 2. Win32 Liveness Fix & Duplicate-Supervisor Guard

Earlier `os.kill(pid, 0)` behavior on Windows falsely treated an existing PID as stale. After replacing `_pid_alive()` with Win32 `OpenProcess` + `GetExitCodeProcess`:

- `[2026-12-26T06:53:14.274522+00:00] [SUP_PID=7240] SUPERVISOR_STARTED`
- `[2026-12-26T06:53:14.283812+00:00] [SUP_PID=7240] WORKER_SPAWNED worker_pid=9264 restart_count=1`
- `[2026-12-26T06:53:20.397215+00:00] [SUP_PID=21232] DUPLICATE_SUPERVISOR_BLOCKED existing_pid=7240` (`DUP_RC=0`)

### 3. Child-Worker Kill & Automatic Restart Recovery

With `SUP_PID=20748` running:

1. Initial child worker: `WRK_PID_1=6544` (venv shim `21788`) recorded `heartbeat_id=11`, `cycle_number=11`, `ALIVE_CONTINUOUS` at `2026-12-26T06:54:18.465629+00:00`.
2. Killed ONLY child worker `6544` (`Stop-Process -Id 6544 -Force`).
3. Supervisor log recorded:
   - `[2026-12-26T06:54:18.758276+00:00] [SUP_PID=20748] WORKER_EXITED worker_pid=21788 rc=4294967295 ran_sec=9.03`
   - `[2026-12-26T06:54:18.758615+00:00] [SUP_PID=20748] RESTARTING_AFTER_BACKOFF sec=2`
   - `[2026-12-26T06:54:20.770466+00:00] [SUP_PID=20748] CLEANED_STALE_WORKER_PID old_worker_pid=6544`
   - `[2026-12-26T06:54:20.772933+00:00] [SUP_PID=20748] WORKER_SPAWNED worker_pid=21052 restart_count=2`
4. Respawned distinct child worker `WRK_PID_2=7192` recorded `heartbeat_id=12`, `cycle_number=12`, `ALIVE_CONTINUOUS` at `2026-12-26T06:54:25.849591+00:00`.

### 4. SQLite & Microstructure Archive Integrity

- `PRAGMA quick_check`: `ok`
- `shadow_challenger_campaigns`: `6`
- `shadow_virtual_accounts`: `7`
- `shadow_threshold_registry`: `24`
- `shadow_live_predictions`: `6`
- `shadow_paper_positions`: `3` (`C01`, `C02`, `C05` — all `ENTRY_PENDING`, `LEVEL_B_EXPLORATORY_PAPER`, `MANUAL_SIGNAL_NOT_READY`, `broker_pnl_delta = 0.0`)
- `shadow_worker_heartbeats`: `12` (latest `heartbeat_id=12`, `pid=7192`, `ALIVE_CONTINUOUS`)
- `shadow_ws_status`: `1`
- `data/microstructure_archive/`: `26` Zstd Parquet files

### 5. Deterministic Pytest Suites

Ran all `39` suites sequentially with `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`:

- `SUITE_COUNT=39`
- `197 passed in 9.84s`

## Operational Note: Surviving Terminal / Agent Harness Exit

Processes launched inside this agent harness's `run_command` shell are terminated when the harness Job Object / server restarts, even when started with `Start-Process -WindowStyle Hidden`. For permanent Windows persistence outside the agent session, run once from a normal PowerShell window:

```powershell
powershell -ExecutionPolicy Bypass -File "E:\AI tool for tr\scripts\register_shadow_worker_task.ps1"
Start-ScheduledTask -TaskName "AITradingTerminal_ShadowSupervisor"
```

The test supervisor and child processes used for verification were cleanly stopped and PID files removed so no orphaned test process remains.

## Honest Remaining Blockers

- **Prospective maturity (`PENDING_MATURITY`):** Genuine forward outcomes for `C01`–`C06` and the 3 `ENTRY_PENDING` paper positions have not yet matured into independent validated PnL.
- **Probability calibration:** No independently validated calibrated probability surface yet.
- **WebSocket `aggTrade` events:** Combined stream returned `agg_trade_events = 0` in the 16.01s capture window; investigate/verify separate `aggTrade` stream if real-time aggressive trade fills are required.
- **Isolated research tooling / external reviews:** `Qlib` / `RD-Agent` / `PySR` isolated Python 3.11 environments, Electron UI verification, independent human review, and India regulatory/legal review remain outstanding.
- **Windows task registration:** `register_shadow_worker_task.ps1` is provided but not yet executed by the operator for permanent logon persistence.
