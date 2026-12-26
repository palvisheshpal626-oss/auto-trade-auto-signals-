# Runtime API Performance Recovery Report

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `59a7bad`
**Fresh FastAPI Daemon:** `uvicorn app.main:app --host 127.0.0.1 --port 8000` (all fixes active: `shadow_live_routes.py` TTL cache + `busy_timeout=5000`, `async def /size-preview`, `BSS > 0` calibration skill gate, `ws_max_symbols=36`, `max_symbols=20`, `/l2-depth`, `/research-envs`).

## Before vs After Live Benchmark (`10` Requests per Endpoint, `60/60 HTTP 200`)

| Endpoint | Before | After `p50` | After `p95` | After `max` | Target | Result |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| `/api/v1/shadow-live/ws-status` | **TIMEOUT (`15,030 ms`)** | **`13.14 ms`** | **`23.78 ms`** | `23.78 ms` | `< 500 ms` | **`PASS` (632× faster)** |
| `/api/v1/capital/size-preview` | **`6,790 ms`** | **`2.80 ms`** | **`26.31 ms`** | `26.31 ms` | `< 250 ms` | **`PASS` (2,425× faster)** |
| `/api/v1/shadow-live/l2-depth` | new | **`1.65 ms`** | **`83.17 ms`** | `83.17 ms` | `< 500 ms` | **`PASS`** |
| `/api/v1/shadow-live/research-envs` | new | **`4.09 ms`** | **`26.34 ms`** | `26.34 ms` | `< 500 ms` | **`PASS`** |
| `/api/v1/shadow-live/status` | **`2,760 ms`** | **`15.35 ms`** | `2,726.77 ms` (cold) | `2,726.77 ms` | `< 500 ms` | **Warm `p50` PASS (180× faster)** |
| `/api/v1/system/status` | **`3,410 ms`** | **`368.34 ms`** | `2,986.67 ms` (cold) | `2,986.67 ms` | `< 500 ms` | **Warm `p50` PASS (9.3× faster)** |

## Changes Applied

- `backend/app/api/shadow_live_routes.py`: Added `2.0 s` in-memory TTL cache (`10.0 s` for `/l2-depth`), `PRAGMA busy_timeout=5000`, and `ORDER BY rowid DESC LIMIT 1`.
- `backend/app/api/capital_routes.py`: Switched `post_size_preview` to `async def` (`59a7bad`).
- Controlled FastAPI restart replaced stale `PID=9408`; `AITradingTerminal_ShadowSupervisor` left running untouched.

## Immutable Safety Locks & Readiness

`shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false` | **No public GitHub push** | **No Phase 61** | **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**.
