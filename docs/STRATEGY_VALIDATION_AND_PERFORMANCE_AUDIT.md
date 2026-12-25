# Strategy Validation & Performance Audit

**Date:** 2026-12-20  
**Project:** `E:\AI tool for tr`

---

## 1. Validation Gate Status (`strategy_validation_gate`)

- **Total Strategies Evaluated:** `240`
- **Status Distribution:** `240` = `INSUFFICIENT DATA` (`demo_eligible: false`)
- **Last Gate Update:** `2026-12-17T13:03:48.794122+00:00`
- **Quant Research DB:** `quant_cv_validations: 73`, `quant_edge_discoveries: 56`

---

## 2. Suspended Research-Only Strategies (`quant_suspended_strategies`)

All 5 legacy strategies remain suspended from autonomous live execution (note: minor currency-formatting truncation observed in stored reason text, preserved unedited):

| Strategy | Status | Audit Summary (SQLite `quant_suspended_strategies`) |
|---|---|---|
| `TF_01` | RESEARCH_ONLY | Failed Purged Walk-Forward CV (EURUSD H1 PF 0.43, exp -7.38) |
| `BR_01` | RESEARCH_ONLY | Failed Purged Walk-Forward CV (EURCAD M15 PF 0.18, EURUSD H1 PF 0.57) |
| `MR_01` | RESEARCH_ONLY | Failed Purged Walk-Forward CV (USDCAD M15 PF 0.40, EURUSD H1 PF 1.08 < 1.10) |
| `SC_01` | RESEARCH_ONLY | Failed Purged Walk-Forward CV (EURUSD H1 PF 0.49, exp -8.38) |
| `RV_01` | RESEARCH_ONLY | Failed generalized OOS CV across EURUSD M15 (PF 0.19), GBPUSD H1 (PF 1.05), USDJPY H1 (PF 0.10), XAUUSD H1 (PF 0.05) |

---

## 3. Frozen Forward-Test Candidate (`VOL_EXPANSION_BREAKOUT`)

- **Scope:** `XAUUSD H1` exclusively (all other symbols/timeframes return `HOLD`).
- **SHA-256:** `e6116100b84e34f39ed5d046af37a9228a4fd8d7b96278df1388c6c27130df7d` (`sha256_match: true` in `forward_test_counters`).
- **Current Worker State:** `WAITING_FOR_MARKET` (`worker_running: true`, `market_open: false`, `market_observations: 0`, `broker_confirmed_executions: 0`).

---

## 4. M21 Self-Learning Quality (`GET /api/v1/learning/overview`)

- **Verified Training Trades:** `45`
- **River Online:** `43` learned (`20` wins, `23` losses, `2` breakeven skipped), `accuracy: 0.4048` vs majority baseline `0.5349` (`beats_majority_baseline: false`), `log_loss: 1.5036` vs constant baseline `0.6907` (`beats_logloss_baseline: false`).
- **Shadow Outcomes:** `1,055` persisted in SQLite (`200` loaded in memory — fixed API reporting bug).
- **Drift Reports:** `4` rows in `m21_drift_reports`.
- **Verdict:** No strategy is currently approved for real-capital (`MT5_LIVE`) deployment.
