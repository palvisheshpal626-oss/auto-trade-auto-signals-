# Crypto Win Rate and Probability Calibration Report

**Generated UTC:** `2026-12-23T05:27:00Z`  
**Source Database:** `E:\AI tool for tr\data\sqlite\trading_system.db` (`cf_signals`, `SHADOW` mode)  
**Module:** `backend/app/crypto_futures/probability_engine.py` (`PROB_MODEL_VERSION = "cf-platt-cal-v1.0.0"`)

## 1. Strict Metric Definitions (Never Conflated)

| Concept | Definition | Current Value |
|---|---|---|
| Signal Ranking Score | 13-component deterministic 0–100 heuristic (`compute_transparent_rank`) | Per-signal (e.g., `68.75`); **NOT a win probability** |
| Technical Agreement | MTF / indicator alignment label | e.g., `MIXED`, `BULLISH_ALIGNED` |
| Observed Win Rate | `wins / (wins + losses) * 100` (`breakeven` reported separately) | **`62.50%`** (`5 / 8`, Wilson 95% CI: `30.57%–86.32%`) |
| Profitable per 10 Resolved | `wins / (wins + losses + breakeven) * 10` | **`6.25 / 10`** (scaled; **< 10 resolved!**) |
| Profit Factor | `gross_profit_net_r / gross_loss_net_r` (or `None` + `UNDEFINED — NO LOSSES OBSERVED`) | **`3.41`** (`DEFINED`) |
| Calibrated Win Probability | Chronological Platt scaling (`LogisticRegression`, 60/40 split, Brier `< 0.25`) | **`WIN PROBABILITY: UNAVAILABLE`** |

## 2. Answering "10 Mein Se Kitne Profit?" (`GET /api/v1/crypto-futures/performance/ten-signal-view`)

Captured live at `2026-12-23T05:22Z` (`cf_phase2_live_api.json`):

| Window | Resolved | W / L / BE | Profit / 10 (Scaled) | Win Rate (Wilson 95% CI) | PF | Net Exp (R) | Full Window? |
|---|---:|---|---:|---|---:|---:|---|
| Last 10 Resolved | `8` | `5 / 3 / 0` | **`6.25`** | `62.5%` (`30.57%–86.32%`) | `3.41` | `+0.9301R` | **No** (`8 < 10`) |
| Last 50 Resolved | `8` | `5 / 3 / 0` | `6.25` | `62.5%` (`30.57%–86.32%`) | `3.41` | `+0.9301R` | No (`8 < 50`) |
| Last 100 Resolved | `8` | `5 / 3 / 0` | `6.25` | `62.5%` (`30.57%–86.32%`) | `3.41` | `+0.9301R` | No (`8 < 100`) |
| All-Time Resolved | `8` | `5 / 3 / 0` | `6.25` | `62.5%` (`30.57%–86.32%`) | `3.41` | `+0.9301R` | Yes (`all`) |
| LONG Resolved | `7` | `5 / 2 / 0` | `7.14` | `71.43%` (`35.89%–91.78%`) | `5.10` | `+1.2091R` | Yes (`all`) |
| SHORT Resolved | `1` | `0 / 1 / 0` | `0.00` | `0.0%` (`0.0%–79.35%`) | `0.0` | `-1.0233R` | Yes (`all`) |

- **Completed integer groups of 10:** `0` (`8` resolved < `10`).
- **Time window covered:** `2026-12-22T20:00:00+00:00` → `2026-12-22T23:30:00+00:00`.
- **Statistical caution:** The 95% Wilson confidence interval on `5 / 8` spans **`30.57%` to `86.32%`** — consistent with both a losing 35% strategy and a winning 80% strategy!

## 3. Probability Calibration Engine Status (`GET /api/v1/crypto-futures/calibration`)

- **Model version:** `cf-platt-cal-v1.0.0`
- **Method:** Chronological Platt scaling (`60%` train / `40%` holdout, generation-time `rank_score / 100.0` feature only, zero leakage)
- **Current status:** **`UNAVAILABLE`** (`WIN PROBABILITY: UNAVAILABLE`)
- **Sample size vs gates:** `8 / 30` minimum eligibility floor (`60+` required for promotion plus holdout `Brier < 0.25`)
- **Brier Score / Log Loss / Reliability Diagram:** `null / null / []` (honestly uncomputed below `n=30`)
- **Synthetic `TEST_FIXTURE` check (`test_wilson_ci_and_probability_calibration_gates`):** Verified that `n=10` returns `UNAVAILABLE` and `predict_calibrated_prob() -> None`, while an isolated `n=80` correlated `TEST_FIXTURE` dataset cleanly fits Platt scaling, emits Brier `< 0.25`, log loss, reliability bins, and monotonic probabilities.

## 4. Final Verdict

- **IMPLEMENTED:** `probability_engine.py` (Wilson 95% CI, exact `wins/(wins+losses)` denominator, `profitable_per_10`, completed groups of 10, zero-sentinel PF, chronological Platt scaling + Brier/log-loss/reliability diagram, `UNAVAILABLE` guard), API endpoints `/performance/ten-signal-view` and `/calibration`, UI Tab 4 panels, and MOTI intents.
- **VERIFIED:** Live `n=8` stats (`5W/3L/0BE`, `62.5%`, CI `30.57–86.32%`, `PF=3.41`), `WIN PROBABILITY: UNAVAILABLE`, unit tests (`test_win_rate_breakeven_ten_view_and_zero_loss_pf`, `test_wilson_ci_and_probability_calibration_gates`), MOTI `CF_OUT_OF_10` / `CF_PROBABILITY_STATUS`, and browser Tab 4 render (`0` errors).
- **PARTIALLY VERIFIED:** Reliability diagram rendering on real data (empty until `n >= 30` live resolved trades; verified via `TEST_FIXTURE`).
- **FAILED:** None in mathematical implementation.
- **NOT TESTED:** Live out-of-sample Platt calibration performance (`8 < 30` floor; `60+` promotion target); isotonic regression comparison once `n >= 100`.
- **NOT READY FOR DEMO / LIVE:** Calibrated probability is unavailable.
