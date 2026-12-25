# Phase 19.2 — Probability Calibration Report

**Timestamp (UTC):** 2026-12-23T07:59Z  
**Model:** `cf-platt-cal-v1.0.0` (Platt Scaling on generation-time `rank_score`)

## 1. Current Calibration Readiness

| Metric | Value | Requirement | Status |
|---|---:|---:|---|
| Genuine Resolved SHADOW Signals | **`13`** (`5W / 8L / 0BE`) | `>= 30` floor / `>= 60` promo | **`FORWARD_COLLECTION_IN_PROGRESS`** |
| Remaining to Calibration Floor (`30`) | **`17`** | — | Pending genuine market resolution |
| Remaining to Promotion Floor (`60`) | **`47`** | — | Pending genuine market resolution |
| Observed Win Rate | `38.46%` (CI `17.71%–64.48%`) | — | Too wide for execution gating |
| Calibrated Probability Available? | **`false`** | `true` | **`WIN PROBABILITY: UNAVAILABLE`** |

## 2. Integrity Guarantees

- Uncalibrated AI confidence or ranking scores are **never** substituted for calibrated probabilities.
- Historical backtest trades are **never** mixed into the forward SHADOW calibration sample.
- Minimum `R:R = 1.80` and probability thresholds remain untouched.
