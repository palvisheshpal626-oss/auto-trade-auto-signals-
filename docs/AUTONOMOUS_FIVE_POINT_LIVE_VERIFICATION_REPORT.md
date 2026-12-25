# AUTONOMOUS FIVE-POINT LIVE VERIFICATION REPORT

**Verification Timestamp (UTC):** `2026-12-19T12:27:31.439799+00:00` (Saturday — Weekend Market Close)  
**Project Path:** `E:\AI tool for tr`  
**Verification Mode:** **STRICTLY READ-ONLY** (`MT5_DEMO` only, `MT5_LIVE` disabled, `0` orders placed/modified/closed)

---

## Executive Summary

| Check | Requirement | Verdict | Key Observed Evidence |
|---|---|---|---|
| **Check 1** | Market Scanning | **BLOCKED** | MT5 connected (`13,133` symbols, `11,176` tradable), **`0` open markets** (weekend close), Autonomous Controller currently `STOPPED` after latest backend restart (`cycles=0`, `scans=0`). |
| **Check 2** | Calibrated Probability | **FAIL** | `4,319` Hunter evaluations: **`3,512` NULL** (`3,437 UNCALIBRATED`, `75 INSUFFICIENT_DATA`), `807` valid (`avg 0.3789`, `>=80%: 5`); all `80–100%` calibration bands report `0` observations (`INSUFFICIENT_DATA`). |
| **Check 3** | Genuine PASS Candidates | **FAIL** | **`0` PASS** (`807 REJECT`, `3,512 ABSTAIN` all-time; `0 PASS`, `87 REJECT`, `208 ABSTAIN` in last 24h). |
| **Check 4** | M18 Signal Validation | **PASS (Safety) / INSUFFICIENT EVIDENCE (Approvals)** | Last 24h: **`0` approvals**, **`9` rejections** (`R05` stale Saturday `XAUUSD` quote `27,233.1s > 5.0s`, `R10`, `R01`, `R12`). All-time: `52` approvals, `166` rejections. |
| **Check 5** | M19 DEMO Execution | **INSUFFICIENT EVIDENCE** | `0` M18-approved signals forwarded to M19 in last 24h / Cycle 13. Live MT5 (`5060453829`) has `$96,033.43` balance/equity, `0` open positions, `0` pending orders, `account_sync = SYNCED` (`27` deals, `26` history orders). |

---

## CHECK 1 — MARKET SCANNING (`BLOCKED`)

- **MT5 Connection:** `mt5_connected: true` (`MetaQuotes-Demo`, Login `5060453829`, `trade_mode: 0` DEMO).
- **Broker Universe:** `13,133` total symbols; `11,176` tradable (`trade_mode != 0`); **`0` currently open markets** (`tick_age <= 300s`).
- **Live Backend State (`GET /api/v1/autonomous/status`, `/api/v1/scanner/overview`, `/api/v1/opportunities/hunter/status`):**
  - `AutonomousMasterController`: `effective_state: STOPPED`, `worker_status.worker_running: false` (backend was restarted for the MOTI fix and `START` was not re-triggered during this read-only check).
  - `M02 Scanner`: `total_discovered: 13133`, `total_scanned: 350`, `unique_scanned_count: 13133`, `remaining_in_universe: 0`, `last_scan_utc: null`.
  - `Hunter`: `state: HUNTING_FOR_80_PERCENT_SETUP`, `scan_id: gscan-b18d9793`, `heartbeat_utc: 2026-12-19T12:27:32.697187+00:00`, `next_scan_utc: 2026-12-19T12:27:47.697187+00:00`.

---

## CHECK 2 — CALIBRATED PROBABILITY (`FAIL`)

Queried directly from `hunter_candidate_evaluations` (`4,319` rows) and `GET /api/v1/opportunities/hunter/status`:
- **Total Evaluations:** `4,319`
- **Calibrated Probability NULL Count:** `3,512` (`3,437` `UNCALIBRATED`, `75` `INSUFFICIENT_DATA`)
- **Valid Calibrated Probability Count:** `807` (`min: 0.0`, `max: 1.0`, `avg: 0.3789`):
  - `>= 80%`: `5`
  - `70% – 80%`: `54`
  - `< 70%`: `748`
- **Configured Threshold:** `min_calibrated_win_probability = 0.70` (Hunter 80% strict gate active).
- **Calibration Data Sufficiency (`80–85%`, `85–90%`, `90–95%`, `95–100%`):** `0` observations across all four bands (`status: INSUFFICIENT_DATA`).
- **Exact Reason for NULLs:** `Probability is UNCALIBRATED (calibrated_probability=null); cannot pass strict gate` (`3,437`) and `Probability is INSUFFICIENT_DATA (calibrated_probability=null)` (`75`).

---

## CHECK 3 — GENUINE PASS CANDIDATES (`FAIL`)

- **All-Time (`4,319`):** `PASS: 0`, `REJECT: 807`, `ABSTAIN: 3,512`.
- **Last 24 Hours (`295`):** `PASS: 0`, `REJECT: 87`, `ABSTAIN: 208`.
- **Top Strategies:** `TF_01` (`ABSTAIN 1,736 / REJECT 459`), `RV_01` (`ABSTAIN 770 / REJECT 209`), `MR_01` (`ABSTAIN 312 / REJECT 60`), `TF_02` (`ABSTAIN 160`), `QS_01` (`ABSTAIN 119 / REJECT 29`), `SC_01` (`ABSTAIN 99 / REJECT 1`), `SMC_01` (`ABSTAIN 90`), `BR_01` (`ABSTAIN 63 / REJECT 8`).
- **Top Failure Reasons:**
  1. `Probability is UNCALIBRATED (calibrated_probability=null); cannot pass strict gate` (`3,437`)
  2. `Regime mismatch: Market regime is UNCERTAIN; WAIT/ABSTAIN preferred` (`2,890`)
  3. `Expected Net Value (-0.175R) is not positive` (`299`)
  4. `Calibrated probability 31.25% < 80.0% required` (`297`)

---

## CHECK 4 — M18 SIGNAL VALIDATION (`PASS` for Safety / `INSUFFICIENT EVIDENCE` for Live Approvals)

- **Last 24h:** `0` M18 approvals, `9` M18 rejections:
  - `rrej_3533db79fea3` (`2026-12-19T06:33:52Z`): `XAUUSD BUY VOL_EXPANSION_BREAKOUT` — `R05` (`Quote age 27233.1s exceeds 5.0s`)
  - `rrej_1a2546ad59b7` (`2026-12-19T06:32:29Z`): `XAUUSD BUY VOL_EXPANSION_BREAKOUT` — `R05` (`Quote age 27150.0s exceeds 5.0s`)
  - `rrej_52aef5232825`, `rrej_e2b3d430382b`, `rrej_4a625e0468a0` (`05:33:38–57Z`): `EURUSD BUY TF_01` — `R10` (`Daily drawdown 5.06% >= 2.00%`)
  - `rrej_98478def982c`, `rrej_1caa4dc9f6e1`, `rrej_dbede7f81c32`, `rrej_c7c303d323cf` (`05:31:14–05:33:09Z`): `EURUSD BUY AUDIT_TEST / TF_01` — `R01` / `R12` (`R12 Total Drawdown 89.47% breached`)
- **All-Time Historical:** `52` approvals, `166` rejections.

---

## CHECK 5 — M19 DEMO EXECUTION (`INSUFFICIENT EVIDENCE`)

- **Live MT5 Account (`5060453829`, `MetaQuotes-Demo`):** Balance `$96,033.43`, Equity `$96,033.43`, `0` live open positions, `0` live pending orders, `MT5_LIVE` disabled (`allow_live_execution: false`).
- **Cycle 13 & Last 24h Execution:** `0` M18-approved signals forwarded to M19, `0` new Cycle 13 trades (`m19_trades_24h: 0`). (The `28` `m19_orders` rows with `updated_at_utc` in the last 24h are legacy Dec 16–17 orders re-persisted during startup recovery; `m19_trades_all_time = 16`).
- **Account Sync (`GET /api/v1/execution/account-sync/snapshot`):** `status: SYNCED`, `last_sync_utc: 2026-12-19T12:27:29.369921+00:00`, `27` deals, `26` history orders, `12` grouped positions, `1` balance operation (`+$100,000.00`).
