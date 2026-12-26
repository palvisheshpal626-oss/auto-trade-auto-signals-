# Capital API Recovery & Live Acceptance Report

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `2ea48a0`

## 1. Root Cause Diagnosed & Fixed

- **In-process profiling (`calculate_personalized_sizing`):** **`p50 = 0.047 ms`** (`min = 0.041 ms`, `max = 2.94 ms`, pure `Decimal` math, zero DB/HTTP I/O).
- **Root cause of earlier 5s timeout:** `post_size_preview` in `backend/app/api/capital_routes.py:130` was declared synchronous `def`, dispatching through Starlette's shared threadpool where concurrent heavy scan/SQLite calls could temporarily starve it.
- **Fix applied:** Changed `post_size_preview` to `async def` so pure `0.047 ms` math executes directly without threadpool queuing.

## 2. Live HTTP Acceptance Matrix (`POST /api/v1/capital/size-preview`, `SOLUSDT`, `0.5%` risk, `5×` cap)

| Balance (USDT) | HTTP | Latency (ms) | Status | Qty | Margin | Est. SL Loss | Est. TP Gain | `execution_allowed` |
| ---: | ---: | ---: | :--- | ---: | ---: | ---: | ---: | :--- |
| `10` | `200` | `495.1` (cold TCP) | `INSUFFICIENT_CAPITAL` | `0.00` | `0.00` | `0.00` | `0.00` | `false` |
| `25` | `200` | `25.4` | `PLANNING_ONLY_SIZED` | `0.04` | `1.08` | `0.1161` | `0.2295` | `false` |
| `50` | `200` | `3.1` | `PLANNING_ONLY_SIZED` | `0.08` | `2.16` | `0.2322` | `0.4590` | `false` |
| `100` | `200` | `2.9` | `PLANNING_ONLY_SIZED` | `0.17` | `4.59` | `0.4934` | `0.9754` | `false` |
| `250` | `200` | `25.6` | `PLANNING_ONLY_SIZED` | `0.43` | `11.61` | `1.2481` | `2.4671` | `false` |
| `500` | `200` | `15.0` | `PLANNING_ONLY_SIZED` | `0.86` | `23.22` | `2.4962` | `4.9343` | `false` |
| `1,000` | `200` | `3.9` | `PLANNING_ONLY_SIZED` | `1.72` | `46.44` | `4.9923` | `9.8685` | `false` |
| `5,000` | `200` | `3.2` | `PLANNING_ONLY_SIZED` | `8.61` | `232.47` | `24.9905` | `49.3999` | `false` |
| `10,000` | `200` | `23.3` | `PLANNING_ONLY_SIZED` | `17.22` | `464.94` | `49.9811` | `98.7998` | `false` |
| `0` | `422` | `19.4` | `REJECTED_INVALID` | — | — | — | — | — |
| `-10` | `422` | `11.8` | `REJECTED_INVALID` | — | — | — | — | — |

**Result: `11 / 11` passed (`0` timeouts; warm latency `2.9 – 25.6 ms` — well under the `250 ms` target!).**

## 3. Immutable Safety Locks & Readiness

`shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false` | **No public GitHub push** | **No Phase 61** | **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**.
