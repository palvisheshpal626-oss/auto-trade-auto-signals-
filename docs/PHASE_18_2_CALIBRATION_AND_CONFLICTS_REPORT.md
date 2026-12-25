# Phase 18.2 — Probability Calibration & Signal Conflicts Report

**Timestamp (UTC):** 2026-12-23T06:51:54Z  
**Execution Mode:** `SHADOW` / `DATA_ONLY`

## 1. Forward Shadow Signal Performance & Calibration

| Metric | Value |
|---|---:|
| Total Signals (snapshot `phase18_2_live_evidence.json`) | `245` (`20 LONG`, `23 SHORT`, `202 WAIT`) |
| Resolved Win/Loss Signals | `11` (`5W / 6L / 0BE`) |
| Observed Win Rate | `45.45%` (Wilson 95% CI: `21.27%–71.99%`) |
| Profit Factor | `1.711` (`DEFINED`) |
| Expectancy (Net R) | `+0.3978R` |
| Max Drawdown | `4.0814R` |
| Calibration Model | `cf-platt-cal-v1.0.0` (Platt scaling) |
| Calibration Floor / Promotion Floor | `30` / `60` resolved signals |
| Calibration Status | **`UNAVAILABLE` (`FORWARD_COLLECTION_IN_PROGRESS`: `11/30`)** |

Uncalibrated probabilities are **never** substituted for calibrated probabilities.

## 2. Opposing Signal Conflict Governance

Policy: **`PRESERVE_BOTH_BLOCK_QUALIFICATION`** (no signal is deleted or silently hidden).

Verified live on `GET /api/v1/crypto-futures/conflicts` and `/crypto-futures` Tab 3:
- `total_conflicts`: `2` (`same_tf_conflicts`: `2`, `cross_tf_conflicts`: `0`)
- **`BTCUSDT`** (`SAME_TF_CONFLICT` / `CONFLICT_BLOCKED`): LONG (`cfs-a05d9bf264`, `cfs-c47ad3f1b3`, `cfs-77714b7782`, `cfs-547b033558`) vs SHORT (`cfs-7ddde3deed`)
- **`BTWUSDT`** (`SAME_TF_CONFLICT` / `CONFLICT_BLOCKED`): LONG (`cfs-c8603b0ce6`) vs SHORT (`cfs-3a3f43853e`, `cfs-bc246effee`, `cfs-0cb5567e17`, `cfs-9ccef3c195`)

## 3. Verdict

- Calibration: `FORWARD_COLLECTION_IN_PROGRESS` (`11/30`).
- Conflict Governance: `VERIFIED_PASS` (both directions preserved, qualification safely blocked).
