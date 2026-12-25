# AUTONOMOUS 24-HOUR ZERO-TRADE ROOT-CAUSE REPORT

**Date:** 2026-12-19 17:33 IST (Saturday — Weekend Market Close)  
**Project Path:** `E:\AI tool for tr`  
**Execution Mode:** `MT5_DEMO` ONLY (`allow_live_execution = false`)

---

## 1. Actual 24–36 Hour Activity Statistics (Persisted SQLite Evidence)

Queried directly from `E:\AI tool for tr\data\sqlite\trading_system.db` (`cutoff = last 36h`):

| Metric | Observed Persisted Count | Source Table |
|---|---:|---|
| **Symbols Discovered** | `13,133` | `m02_scanner_state` / MT5 |
| **Hunter Candidate Evaluations (36h)** | `4,074` (`4,319` all-time) | `hunter_candidate_evaluations` |
| **Hunter Decisions (36h)** | `3,296 ABSTAIN`, `778 REJECT`, `0 PASS` | `hunter_candidate_evaluations` |
| **FundManager Signals Generated (36h)** | `1,190` (`1,276` all-time) | `fund_manager_signals` |
| **Signals Rejected Pre-M18 (36h)** | `1,190` (`100%` of FundManager signals) | `fund_manager_decisions` (`SIGNAL_REJECTED: 1190`) |
| **M18 Approvals (36h)** | `0` (`52` all-time) | `m18_approvals` |
| **M18 Rejections (36h)** | `10` (`166` all-time) | `m18_rejections` |
| **M19 New Autonomous DEMO Orders (36h)** | `0` (`28` all-time from Dec 16–17) | `m19_orders` |
| **Live Worker Cycles / Scans Verified** | `8` cycles earlier + `1` post-fix (`60s` interval) | `fund_manager_state` |

---

## 2. Exact Blocking Stages & Rejection Reasons

1. **Friday Open Market (`2026-12-18`, `4,074` Hunter evaluations + `1,190` FundManager signals):**
   - **Pre-M18 Score / Strategy / 80% Hunter Gates (Legitimate Protections):**
     - `FundManager` rejected candidates before M18 due to `Score < 72.0` (e.g., `CADSEK BUY RV_01 Score 61.49 < 72.0`, `EURGBP BUY MR_01 Score 63.73 < 72.0`), `strategy_validation_gate` (`240` strategies `demo_eligible: false`), `quant_suspended_strategies` (`TF_01`, `BR_01`, `MR_01`, `SC_01`, `RV_01`), and the **80% Hunter Gate**:
       - `Probability is UNCALIBRATED (calibrated_probability=null)` (`ABSTAIN`)
       - `Calibrated probability 39.22% < 70.0% required` (`REJECT`)
       - `Expected Net Value (-0.7249R / -1.0304R / -0.4654R) is not positive`
       - `Market regime is UNCERTAIN; WAIT/ABSTAIN preferred`
2. **M18 Rejections (36h, `10` rows — mostly automated preflight/test checks):**
   - `R10` (`3` rows): `EURUSD BUY TF_01` — `Daily drawdown 5.06% >= 2.00%` (`2026-12-19T05:33:38–57Z`)
   - `R01` (`3` rows): Kill switch tests
   - `R05` (`2` rows): `XAUUSD BUY VOL_EXPANSION_BREAKOUT` — `Quote age 27233.1s exceeds 5.0s` (`2026-12-19T06:32–33Z`, Saturday close)
   - `R14` (`1` row), `R12` (`1` row)
3. **Current Weekend Close (`2026-12-19`):**
   - All `13,133` `MetaQuotes-Demo` symbols are closed (`tick_age > 45,000s`), so `GlobalOpportunityEngine` yields `0` ranked candidates (`NO_QUALIFYING_SETUP`).

---

## 3. Confirmed Code Bugs Found & Fixed

1. **Stale Scanner Bug ([fund_manager/engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/fund_manager/engine.py#L973-L983)):**
   - **Defect:** `FundManager.run_single_cycle()` previously called `opp_engine.scan_all_markets(primary_timeframe="M15", max_candidates=10, refresh_scanner=False)`, never refreshing `M02` live ticks/candles and never scanning `H1` (where the frozen validated `VOL_EXPANSION_BREAKOUT` `XAUUSD H1` lives).
   - **Fix:** Alternates `scan_tf` between `"H1"` and `"M15"`, passes `refresh_scanner=True`, and records `current_symbol`, `current_timeframe`, `pre_m18_rejections`, `m18_approvals`, `m18_rejections`, `top_rejection_reason`, and `current_pipeline_blocker`.
2. **Scanner Refresh Short-Circuit ([opportunities/engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/opportunities/engine.py#L315-L327)):**
   - **Defect:** `_scan_all_markets_locked()` previously gated `run_scan_cycle()` on `total_scanned == 0`, so once any scan had completed, `refresh_scanner=True` never refreshed `M02` again.
   - **Fix:** Refreshes `M02` when `total_scanned == 0` OR `time.monotonic() - _last_scanner_refresh_ts >= 55.0`.
3. **Live Diagnostic Dashboard ([controller.py](file:///E:/AI%20tool%20for%20tr/backend/app/autonomous/controller.py#L631-L640), [autonomous/page.tsx](file:///E:/AI%20tool%20for%20tr/frontend/src/app/autonomous/page.tsx)):**
   - Added `Scan Coverage %`, `Pre-M18 Rejections`, `M18 Approvals/Rejections`, `Current Blocker`, `Next Scan`, `Current Symbol/TF`, and `Worker Heartbeat`.

---

## 4. Verification & Remaining Blockers

- **Continuous Scanning Verified:** Live `FundManager` worker wakes every `60s` (`cycles_completed` advanced `1` → `8` prior to restart, and `1` cycle completed post-restart with `last_scan_utc = 2026-12-19T12:02:46Z`, `next_scan_utc = 2026-12-19T12:03:46Z`, `current_timeframe = H1`).
- **Backend (`pytest`):** **`10 passed, 1 warning in 23.99s`** (`tests/test_autonomous_master_controller.py`, `tests/test_mt5_live_account_sync.py`, `tests/test_cycle13_phase_isolation.py`, `tests/test_cycle12_multi_market_validation.py`, `tests/test_m18_risk_engine.py`, `tests/test_m19_execution.py`).
- **Frontend TypeScript (`npx tsc --noEmit`):** Exited with code `0`.
- **Remaining Blocker:** All `13,133` broker markets are closed for Saturday `2026-12-19` (`NO_QUALIFYING_SETUP`); additionally, uncalibrated/uncertain-regime strategies are intentionally blocked by the preserved `80%` probability and M18 risk gates (`0` forced trades).
