# Phase 18 Baseline Forensic Audit

**Validator Version:** `cf-prospective-validator-v18.0.0`
**Generated (UTC):** `2026-12-25T05:16:07.256006+00:00`
**Git Commit:** `e1d17339b73e298951b54e8abff5150df81141c3`
**Campaign ID:** `p18-exploratory_-55c86881` (`EXPLORATORY_SHADOW`)
**Campaign Status:** **`WAITING_FOR_ELIGIBLE_CHALLENGER`**
**Phase 17 Entry Gate:** **`NO_ELIGIBLE_CHALLENGER`**
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Demo Readiness:** **`NOT_READY_FOR_DEMO`**
**Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**


## Live SQLite Historical Shadow Forensics (Strictly Separate from New Campaign)
- Total `cf_signals`: **1935** | `execution_eligible = 1`: **`0`** (ZERO unauthorized orders)
- Directions: `WAIT=1465`, `LONG=326`, `SHORT=144`
- Resolved historical trades: **`130`** (`58` W / `72` L, WR **`44.62%`**)
- `cf_expired_signal_settlements`: **190** | `cf_loss_reflexions`: **72** | `cf_learning_events`: **1**

| Outcome | Count | Avg Net R |
| --- | --- | --- |
| EXPIRED | 1436 | None |
| LOSS_SL | 72 | -1.1162 |
| UNRESOLVED | 369 | None |
| WIN_TP1 | 18 | 0.5873 |
| WIN_TP2 | 40 | 1.9619 |
