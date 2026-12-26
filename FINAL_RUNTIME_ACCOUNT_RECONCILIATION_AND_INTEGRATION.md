# Final Runtime Account Reconciliation & Integration Report

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Base commit:** `ff110cf`
- **Scope:** Windows Task Scheduler permission repair, genuine supervisor WS launch, cost-inclusive economic risk accounting, live virtual account reconciliation (`virt-100usdt` floating P&L & margin), batched Zstd Parquet archive completeness (`1140/1140`), and regression verification. No Phase 61 created.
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

## 1. Windows Task Scheduler Permission Repair (`0x80070005`)

**Root cause:** Registering a Windows `AtLogOn` task with an explicit `-Principal` (`Interactive` / `Limited`) requires **Administrator elevation** on Windows 11, which caused `Register-ScheduledTask: Access is denied (0x80070005)` and the follow-up `Start-ScheduledTask: ObjectNotFound (0x80070002)`.

**Fix in** [register_shadow_worker_task.ps1](file:///E:/AI%20tool%20for%20tr/scripts/register_shadow_worker_task.ps1):
- Verified clean non-admin detection (`RC=5`) with zero security/UAC changes.
- **Option A (Recommended — Task Scheduler, worker still runs as `LIMITED` interactive user):**
  Open PowerShell **Run as Administrator**, then run:
  ```powershell
  powershell -ExecutionPolicy Bypass -File "E:\AI tool for tr\scripts\register_shadow_worker_task.ps1"
  Start-ScheduledTask -TaskName "AITradingTerminal_ShadowSupervisor"
  ```
- **Option B (Zero-Admin — User Startup folder shortcut):**
  ```powershell
  powershell -ExecutionPolicy Bypass -File "E:\AI tool for tr\scripts\register_shadow_worker_task.ps1" -FallbackStartupShortcut
  ```
- Post-registration verification (`Get-ScheduledTask` + `Get-ScheduledTaskInfo`) is built into the script.
- Extended [shadow_supervisor.py](file:///E:/AI%20tool%20for%20tr/scripts/shadow_supervisor.py) to spawn **both** `shadow_ws_monitor.py --duration-sec 8` and `shadow_live_worker.py --interval-sec 300` as isolated child processes, updating `shadow_service_health`.

## 2. Preserved `C01` Position & Cost-Inclusive Risk Accounting

Original historical reservation row in `shadow_paper_risk_reservations` was **preserved untouched** (`reserved_risk_usdt = 0.93284`, `qty_decimal = "0.031"`, `entry_price = 1558.97`, `net_rr = 1.9574`, `M18_VIRTUAL_OK`).

Added separate additive table **`shadow_paper_risk_accounting`** for full cost-inclusive accounting on `lvb-C01-ETHUSDT-H1-1798261200000` (`virt-100usdt`):

| Component | Value (USDT) |
|---|---:|
| Gross price-distance risk (`0.031 × \|1558.97 − 1528.8784\|`) | `0.932840` |
| Entry fee (`5 bps`) | `0.024164` |
| Estimated exit fee at SL (`5 bps`) | `0.023698` |
| Estimated stop slippage (`3 bps`) | `0.014219` |
| Estimated funding buffer (`max(live 2.534e-05, 1 bps)`) | `0.004833` |
| **Total reserved economic risk** | **`0.999753`** |
| Account 1% risk budget (`100 USDT`) | `1.000000` |
| Within budget? | **`true`** |

## 3. Live Virtual Account Reconciliation (All 7 Accounts)

Root cause of prior zero floating P&L: `shadow_ws_monitor.py` had not yet propagated open position mark-to-market or margin into `shadow_virtual_accounts`.

Current verified state in SQLite `shadow_virtual_accounts` (mark exit bid `ETHUSDT = 1557.17`, entry `1558.97`, entry fee `0.024164`):

| Account ID | Initial | Equity | Floating P&L | Fees | Used Margin | Free Margin | Reserved Risk | Max DD | Open | Pending | Closed | Broker PnL |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `virt-10usdt` | `10.0` | `10.0` | `0.0` | `0.0` | `0.0` | `10.0` | `0.0` | `0.0` | `0` | `0` | `0` | `0.0` |
| `virt-25usdt` | `25.0` | `25.0` | `0.0` | `0.0` | `0.0` | `25.0` | `0.0` | `0.0` | `0` | `0` | `0` | `0.0` |
| `virt-50usdt` | `50.0` | `50.0` | `0.0` | `0.0` | `0.0` | `50.0` | `0.0` | `0.0` | `0` | `0` | `0` | `0.0` |
| **`virt-100usdt`** | **`100.0`** | **`99.920036`** | **`-0.079964`** | **`0.024164`** | **`48.32807`** | **`51.591966`** | **`0.999753`** | **`0.079964`** | **`1`** | **`2`** | **`0`** | **`0.0`** |
| `virt-250usdt` | `250.0` | `250.0` | `0.0` | `0.0` | `0.0` | `250.0` | `0.0` | `0.0` | `0` | `0` | `0` | `0.0` |
| `virt-500usdt` | `500.0` | `500.0` | `0.0` | `0.0` | `0.0` | `500.0` | `0.0` | `0.0` | `0` | `0` | `0` | `0.0` |
| `virt-1000usdt` | `1000.0` | `1000.0` | `0.0` | `0.0` | `0.0` | `1000.0` | `0.0` | `0.0` | `0` | `0` | `0` | `0.0` |

## 4. Archive Completeness Repair (`6,141 → 500` Root Cause Fixed)

**Root cause:** The previous `shadow_ws_monitor.py` had an intentional `if len(captured) < 500:` buffer cap.

**Fix:** Replaced the 500-row cap with **batched Zstd Parquet writes** (`ARCHIVE_BATCH_SIZE = 2000`) and separate persisted completeness counters (`raw_events`, `parsed_events`, `persisted_events`, `filtered_events`, `dropped_events`, `duplicate_events`, `sequence_gaps`).

Latest live capture (`ws_stream_20261226T070736Z_b001.parquet`):

- `raw_events`: **`1140`**
- `parsed_events`: **`1140`**
- `persisted_events`: **`1140`** (`100%` completeness)
- `filtered_events`: `0` | `dropped_events`: `0` | `duplicate_events`: `0` | `sequence_gaps`: `0`
- `book_ticker_events`: `1012` | `trade_events`: `128` | `agg_trade_events`: `0`
- Total Parquet files in `data/microstructure_archive/`: **`28`**

## 5. Regression & Integrity Verification

- SQLite `PRAGMA quick_check`: `ok`
- Deterministic pytest suites: **`SUITE_COUNT=39`**, **`197 passed in 4.64s`** (includes deterministic `PaperPositionLifecycle` SL/TP/settlement/M21-once tests without forcing live `C01` exit).

## 6. Remaining Mandatory Blockers

- **Permanent Task Scheduler registration:** Operator must run `register_shadow_worker_task.ps1` once in an elevated PowerShell window (Option A) or with `-FallbackStartupShortcut` (Option B).
- **External Binance WS `@aggTrade`/`@markPrice@1s`:** Endpoint emits `0` frames on those streams; monitor uses live `@bookTicker` + `@trade` + REST `/fapi/v1/premiumIndex`.
- **Prospective maturity (`PENDING_MATURITY`):** `C01` remains genuinely `POSITION_OPEN` on `virt-100usdt` (`-0.079964 USDT` unrealized). Zero closed live settlements and no validated probability calibration yet.
- **Isolated research environments:** Full end-to-end `Qlib`, `RD-Agent`, `PySR`/Julia, and `VectorBT` isolated Python 3.11 runs remain pending.
- **Desktop & MOTI hardware checks:** Installed Electron UI visual verification and physical microphone/speaker audio verification (cannot be verified headlessly) remain open.
- **External reviews:** Independent human review and India legal/regulatory review remain open.
