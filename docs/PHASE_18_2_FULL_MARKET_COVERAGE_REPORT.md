# Phase 18.2 — Full Market Coverage Report

**Timestamp (UTC):** 2026-12-23T06:51:54Z  
**Execution Mode:** `SHADOW` / `DATA_ONLY` (`live_trading_enabled = false`)  
**Backup Verified:** `E:\AI tool for tr\data\backups\pre_phase18_2_20261223_063029\trading_system.db` (117,407,744 bytes)

## 1. Universe Accounting (Live Binance USD-M Futures)

| Metric | Value | Source |
|---|---:|---|
| Total Discovered Contracts | `983` | `GET /api/v1/crypto-futures/coverage` |
| Eligible Universe (`PERPETUAL` / `USDT` / `TRADING`) | `517` | `CryptoCoverageScheduler` |
| Excluded Contracts | `466` | Non-USDT / non-perpetual / non-TRADING |
| `full_coverage_claimed` | `false` | Honest progressive coverage gate |

### Excluded Contract Breakdown
- `TRADIFI_PERPETUAL:USDT:TRADING`: `259`
- `PERPETUAL:USDT:SETTLING`: `141`
- `PERPETUAL:USDC:TRADING`: `39`
- `TRADIFI_PERPETUAL:USDC:PENDING_TRADING`: `6`
- `TRADIFI_PERPETUAL:USDC:TRADING`: `7`
- `PERPETUAL:USDC:SETTLING`: `2`, `PERPETUAL:USD1:TRADING`: `2`, `CURRENT_QUARTER:USDT:TRADING`: `2`, `PERPETUAL:U:TRADING`: `2`, `NEXT_QUARTER:USDT:TRADING`: `2`
- `PERPETUAL:BTC:TRADING`: `1`, `PERPETUAL:USDT:PENDING_TRADING`: `1`, `TRADIFI_PERPETUAL:USDT:SETTLING`: `1`, `TRADIFI_PERPETUAL:USD1:TRADING`: `1`

## 2. Progressive Round-Robin Coverage Progression

Implemented in [coverage_scheduler.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/coverage_scheduler.py) using persistent SQLite tables `cf_coverage_state` and `cf_coverage_symbols`. Rate-limit soft cap: `1800` req/window; circuit breaker: `5` consecutive fails / `180s`; backoff: `30s..1800s`.

| Cycle | Scan ID | Result | Window Coverage | % of Eligible | Next RR Cursor |
|---|---|---|---:|---:|---:|
| Baseline (pre-18.2) | — | — | `16 / 517` | `3.09%` | `0` |
| Phase 18.2 Cycle 1 | `cf-b8b1767e2e` | `10/10 OK` | `17 / 517` | `3.29%` | `17` |
| Phase 18.2 Cycle 2 | `cf-868f097b3d` | `10/10 OK` | `24 / 517` | `4.64%` | `24` |
| Phase 18.2 Cycle 3 | `cf-bf26283a15` | `10/10 OK` | `30 / 517` | `5.80%` | `31` |
| Live Browser Check (06:51Z) | `cf-cc5fd95b3d` | `Circuit: CLOSED` | `37 / 517` (`38` hist.) | `7.16%` | `38` |

## 3. Verdict

`PROGRESSIVE_COVERAGE_OPERATIONAL` — Full universe sweep is progressing cleanly with restart recovery, backoff, circuit-breaker protection, and zero false `100%` coverage claims. Remaining eligible symbols at browser check: `480`.
