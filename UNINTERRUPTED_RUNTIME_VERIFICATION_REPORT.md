# Uninterrupted Runtime Verification Report

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Baseline commit:** `39ed5a8`
- **Snapshot captured:** `2026-12-26T12:37:05.750123+00:00`
- **Overall runtime classification:** **`PARTIAL_PASS`** (all live services healthy, zero duplicates, zero corruption; long-duration checkpoints remain `PENDING_REAL_ELAPSED_TIME`).
- **Economic readiness:** **`MANUAL_SIGNAL_NOT_READY` / `WAIT`** (separate from technical runtime health).

## Immutable Safety Lock

`shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false`.

## Live Process Tree (`AITradingTerminal_ShadowSupervisor` = `Running`)

| Service | Launcher PID | Real Python PID | Status | Latest Heartbeat (UTC) |
|---|---:|---:|---|---|
| `shadow_supervisor.py` | `9936` | **`15712`** | `Running` | Started `2026-12-26T12:26:52Z` |
| `shadow_live_worker.py` | `17016` | **`17144`** | `ALIVE_CONTINUOUS` | `2026-12-26T12:32:32.650554+00:00` (`hb=18`, `cycle=19`) |
| `shadow_ws_monitor.py` | `16940` | **`17108`** | `HEALTHY` (`CONNECTED`) | `2026-12-26T12:36:49.891279+00:00` |
| `paper_execution_monitor` | — | **`17108`** | `HEALTHY` (`ACTIVE_VIRTUAL_ONLY`) | `2026-12-26T12:36:49.891...` |
| `market_archive_writer` | — | **`17108`** | `HEALTHY` (`ZSTD_PARQUET_BATCHED_OK`) | `2026-12-26T12:36:49.892577+00:00` |
| `economic_settlement_worker` | — | `17016` | `RUNNING` (`COUPLED_WITH_WORKER`) | `2026-12-26T12:27:05.712228+00:00` |

## Acceptance Target Scorecard

| Target | Measured | Status |
|---|---|---|
| Duplicate predictions | **`0`** | `PASS` |
| Duplicate open fills (same symbol) | **`0`** | `PASS` |
| Duplicate risk reservations | **`0`** | `PASS` |
| SQLite integrity (`PRAGMA quick_check`) | **`ok`** (`177.66 MB`) | `PASS` |
| Unaccounted archive event loss (`sum_parsed == sum_persisted`) | **`0`** (`137,474 / 137,474`) | `PASS` |
| Unauthorized broker orders | **`0`** (`broker_pnl_delta = 0.0`) | `PASS` |
| Deterministic regression suites (`39`) | **`197 passed`** | `PASS` |
| `15m` / `1h` / `6h` / `24h` / `72h` / `7d` / `30d` checkpoints | `10.23m` elapsed | `PENDING_REAL_ELAPSED_TIME` |
| Controlled WS upgrade to `run_ws_persistent()` | Verified separately (`reconnect_count=0`, `1570/1570`) | `PARTIAL_PASS` (active `PID=17108` still on pre-`76ac282` process) |
| Windows sleep/resume & reboot logon test | Requires operator | `OPERATOR_VERIFICATION_REQUIRED` |

## Live Virtual Account (`virt-100usdt`)

- `C01` (`lvb-C01-ETHUSDT-H1-1798261200000`): `POSITION_OPEN` @ `1558.97` (`qty=0.031`, SL `1528.8784`, TP1 `1622.4832`, net RR `1.9574`).
- `current_equity_usdt = 100.369846` | **`floating_pnl_usdt = +0.369846`** | `fees_paid_usdt = 0.024164` | `used_margin_usdt = 48.32807` | `free_margin_usdt = 52.041776` | `reserved_risk_usdt = 0.999753` | `max_drawdown_usdt = 0.079964` | `open = 1` | `pending = 6` | `closed = 0`.
- Other 6 accounts (`10`, `25`, `50`, `250`, `500`, `1000 USDT`): preserved untouched (`open = 0`, `floating_pnl_usdt = 0.0`, `broker_pnl_delta = 0.0`).
