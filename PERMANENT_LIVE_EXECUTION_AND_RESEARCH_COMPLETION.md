# Permanent Live Execution & Research Completion

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Base commit:** `ca8cd92`
- **Scope:** Permanent Task Scheduler hardening, Binance USD-M `aggTrade` root-cause diagnosis & `@trade` repair, live WebSocket-to-paper execution with atomic virtual risk reservations and shared-symbol exposure deduplication, read-only dashboard API extensions, and regression verification. No Phase 61 created.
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

## 1. Windows Task Scheduler & Supervisor

- `AITradingTerminal_ShadowSupervisor` is **NOT yet registered** in Windows Task Scheduler (confirmed via `Get-ScheduledTask`).
- Hardened [register_shadow_worker_task.ps1](file:///E:/AI%20tool%20for%20tr/scripts/register_shadow_worker_task.ps1) with:
  - Verified paths (`E:\AI tool for tr\backend\.venv\Scripts\python.exe`, `E:\AI tool for tr\scripts\shadow_supervisor.py`, working dir `E:\AI tool for tr`).
  - `-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)`.
  - User-level `Interactive` / `Limited` principal (`AtLogOn`), no admin privileges required.
- Extended [shadow_supervisor.py](file:///E:/AI%20tool%20for%20tr/scripts/shadow_supervisor.py) to persist independent health rows in SQLite `shadow_service_health` for `shadow_prediction_worker` and `economic_settlement_worker` alongside the Win32 `OpenProcess` / `GetExitCodeProcess` liveness guard.
- Note: `run_command` processes inside the agent harness terminate on harness/server restart. To activate permanent Windows persistence, run once in a normal PowerShell window:

```powershell
powershell -ExecutionPolicy Bypass -File "E:\AI tool for tr\scripts\register_shadow_worker_task.ps1"
Start-ScheduledTask -TaskName "AITradingTerminal_ShadowSupervisor"
```

## 2. Binance USD-M WebSocket `aggTrade` Root-Cause Diagnosis

Tested four live WebSocket endpoints plus an explicit `SUBSCRIBE` frame against `wss://fstream.binance.com` and REST `https://fapi.binance.com`:

| Probe | Duration | Raw Messages | Observed Streams / Result |
|---|---:|---:|---|
| Combined (`bookTicker` + `aggTrade`) | `20.01s` | `5743` | `btcusdt@bookTicker: 2427`, `ethusdt@bookTicker: 3316`, `aggTrade: 0` |
| `eth_agg_only` (`/ws/ethusdt@aggTrade`) | `20.54s` | `0` | No frames emitted |
| `btc_agg_only` (`/ws/btcusdt@aggTrade`) | `21.53s` | `0` | No frames emitted |
| `eth_mark_only` (`/ws/ethusdt@markPrice@1s`) | `21.64s` | `0` | No frames emitted |
| Explicit `SUBSCRIBE` (`aggTrade`, `trade`, `markPrice@1s`) | `~8s` | `137` | `ack: 1` (`result: null`), **`trade: 136`** (live executed trades!) |
| REST `/fapi/v1/aggTrades?symbol=ETHUSDT&limit=3` | HTTP 200 | `3` | Live executed aggTrades returned |
| REST `/fapi/v1/premiumIndex?symbol=ETHUSDT` | HTTP 200 | `1` | `markPrice: 1558.39`, `indexPrice: 1559.10418605`, `lastFundingRate: 0.00002961` |

**Verified root cause:** On `wss://fstream.binance.com`, `@aggTrade` and `@markPrice@1s` emit 0 frames even after a valid `SUBSCRIBE` ack (`{"result": null}`), while **`@bookTicker` and `@trade` stream live in real time** and REST `/fapi/v1/aggTrades` + `/fapi/v1/premiumIndex` respond live.

**Repair implemented in** [shadow_ws_monitor.py](file:///E:/AI%20tool%20for%20tr/scripts/shadow_ws_monitor.py): subscribes to `@bookTicker`, `@trade`, and `@aggTrade` (counting each separately), fetches live mark/index/funding via REST `/fapi/v1/premiumIndex`, writes Zstd Parquet WS stream snapshots, and evaluates `shadow_paper_positions`.

## 3. Live WebSocket Capture, Archive & Paper Execution

Latest run (`shadow_ws_status` row `id=2`, `2026-12-26T07:01:00.794214+00:00`):

- `raw_events`: **`6141`**
- `book_ticker_events`: **`5445`**
- `trade_events`: **`696`**
- `agg_trade_events`: `0` (tracked honestly)
- `ETHUSDT`: bid `1558.96`, ask `1558.97`, mark `1558.99154264`, index `1559.62883721`, funding `2.875e-05`
- `BTCUSDT`: bid `48975.4`, ask `48975.5`, mark `48976.59163043`
- Archive: `data/microstructure_archive/ws_stream_20261226T070100Z.parquet` (**`500`** rows, Zstd; **`27`** total Parquet files)

### Live Paper Execution (`shadow_paper_positions` & `shadow_paper_risk_reservations`)

| Campaign | Position ID | State | Entry | SL | TP1 | Net RR | Risk Reservation | Broker PnL |
|---|---|---|---:|---:|---:|---:|---|---:|
| `C01` | `lvb-C01-ETHUSDT-H1-1798261200000` | **`POSITION_OPEN`** | `1558.97` | `1528.8784` | `1622.4832` | `1.9574` | `qty=0.031`, `risk=0.93284 USDT` (`100 USDT` ref), `M18_VIRTUAL_OK` | `0.0` |
| `C02` | `lvb-C02-ETHUSDT-H1-1798261200000` | `ENTRY_PENDING` | `1560.08` | `1528.8784` | `1622.4832` | `1.8571` | `DEFERRED_SHARED_SYMBOL_EXPOSURE` | `0.0` |
| `C05` | `lvb-C05-ETHUSDT-H1-1798261200000` | `ENTRY_PENDING` | `1560.08` | `1528.8784` | `1622.4832` | `1.8571` | `DEFERRED_SHARED_SYMBOL_EXPOSURE` | `0.0` |

Shared-symbol exposure deduplication prevented `C02` and `C05` from tripling `ETHUSDT` exposure.

## 4. Virtual Accounts & Campaigns

- `shadow_challenger_campaigns`: `6` (`C01`–`C06`, all preserved as `ACTIVE_EXPLORATORY_SHADOW`).
- `shadow_virtual_accounts`: `7` (`virt-10usdt`, `virt-25usdt`, `virt-50usdt`, `virt-100usdt`, `virt-250usdt`, `virt-500usdt`, `virt-1000usdt`), all with `realized_pnl_usdt = 0.0`, `floating_pnl_usdt = 0.0`, `broker_pnl_delta = 0.0`.
- `shadow_service_health`: `3` active rows populated (`live_ws_monitor`, `paper_execution_monitor`, `market_archive_writer`); `shadow_prediction_worker` and `economic_settlement_worker` rows are written by `shadow_supervisor.py` on next start.

## 5. Dashboard API Extensions

Extended [shadow_live_routes.py](file:///E:/AI%20tool%20for%20tr/backend/app/api/shadow_live_routes.py) with read-only endpoints:
- `GET /shadow-live/services`
- `GET /shadow-live/positions` (includes `reservations`)
- `GET /shadow-live/ws-status`

## 6. Dependency & Environment Audit

- `uv.exe`: `C:\Users\palvi\.local\bin\uv.exe`
- `CPython 3.11.17`: `C:\Users\palvi\AppData\Roaming\uv\python\cpython-3.11.17-windows-x86_64-none\python.exe`
- `research_envs/`: contains `fincept` and `quant_worker.py`
- `backend\.venv` `pip check` (exact 2 known upstream pin conflicts preserved to protect `ccxt` and `hftbacktest`/`nautilus_trader`):
  - `htmldate 1.11.0` / `trafilatura 2.4.0` require `charset_normalizer>=3.5.2/3.5.3` vs `charset-normalizer 3.4.7`.
  - `vectorbt 1.2.2` requires `numpy>=2.4.6` vs `numpy 2.2.6`.

## 7. Regression Tests

- `SUITE_COUNT=39`
- **`197 passed in 4.13s`** (`OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`).
- SQLite `PRAGMA quick_check`: `ok`.

## 8. Remaining Mandatory Blockers

- **Task Scheduler activation:** Operator must run `register_shadow_worker_task.ps1` once in a normal PowerShell window so `AITradingTerminal_ShadowSupervisor` exists and runs permanently after logon.
- **Continuous WS `aggTrade` stream:** External Binance USD-M WS endpoint emits 0 `@aggTrade` and `@markPrice@1s` frames; monitor currently uses live `@trade` + `@bookTicker` + REST `/fapi/v1/premiumIndex`.
- **Prospective maturity (`PENDING_MATURITY`):** `C01` is now `POSITION_OPEN` virtually; zero matured real-world closed settlements yet. No validated probability calibration.
- **Isolated research environments & integrations:** Full `Qlib`, `RD-Agent`, `PySR`/Julia, and `VectorBT` isolated Python 3.11 workflows remain to be executed end-to-end.
- **Desktop & MOTI physical verification:** Installed Electron window rendering and physical microphone/speaker audio verification (cannot be confirmed headlessly without operator hardware) remain open.
- **External reviews:** Independent human review and India regulatory/legal review remain open.
