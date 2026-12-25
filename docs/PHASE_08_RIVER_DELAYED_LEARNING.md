# Phase 08 — River Delayed-Feedback Forensic Audit
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false`
> **Engine:** `cf-directional-ml-v8.0.0` | **Features:** `cf-features-v8.0.0` (`16`) | **Generated:** `2026-12-25T04:32:53.106718+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**


## Side-by-Side Proof of Overlap Leakage vs Strict Delayed Feedback (`+36h`)
| Split | Mode | ROC-AUC | PR-AUC | Brier | BSS | ECE | Calibration | Top-20% WR | Top-20% E[R] (1x) |
|---|---|---|---|---|---|---|---|---|---|
| `POOLED` | Naive immediate `learn_one` (LEAKED) | `0.6073` | `0.4405` | `0.2224` | `+0.0240` | `0.0237` | `INVALID_LEAKED` | `48.29%` | `+0.2832R` |
| `POOLED` | **Strict Delayed (`+36h`)** | **`0.5535`** | **`0.3879`** | **`0.2330`** | **`-0.0227`** | **`0.0641`** | **`CALIBRATION_UNAVAILABLE`** | **`38.65%`** | **`-0.0070R`** |
| `LONG` | **Strict Delayed (`+36h`)** | **`0.5016`** | **`0.3185`** | **`0.2322`** | **`-0.0771`** | **`0.0768`** | **`CALIBRATION_UNAVAILABLE`** | **`32.52%`** | **`-0.2057R`** |
| `SHORT` | **Strict Delayed (`+36h`)** | **`0.5102`** | **`0.3962`** | **`0.2571`** | **`-0.0829`** | **`0.1094`** | **`CALIBRATION_UNAVAILABLE`** | **`42.75%`** | **`+0.1300R`** |

`DelayedFeedbackQueue` in `directional_ml_engine.py` enforces `training_ts_ms >= outcome_available_ts_ms` and deduplicates signal IDs (verified in `test_phase08_delayed_feedback_queue_prevents_leakage_and_duplicates`).
