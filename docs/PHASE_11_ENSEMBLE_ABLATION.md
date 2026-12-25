# Phase 11 — Chronological OOF Ensemble Ablation (`n_test = 6588`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-ensemble-meta-v11.0.0` | **Generated:** `2026-12-25T04:44:41.139471+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

| Model | ROC-AUC | PR-AUC | Brier | BSS | LogLoss | ECE | Calibration | Top-20% WR | Top-20% E[R] (1x) | Top-20% E[R] (2x) |
|---|---|---|---|---|---|---|---|---|---|---|
| `LR` | 0.5042 | 0.3563 | 0.2279 | -0.0005 | 0.6484 | 0.0007 | `CALIBRATION_UNAVAILABLE` | 36.98% | -0.0570R | -0.1484R |
| `RF` | 0.5072 | 0.3596 | 0.2278 | +0.0000 | 0.6481 | 0.0002 | `CALIBRATED_POSITIVE_SKILL` | 36.07% | -0.1257R | -0.2396R |
| `HGB` | 0.5092 | 0.3589 | 0.2278 | -0.0000 | 0.6481 | 0.0022 | `CALIBRATION_UNAVAILABLE` | 34.78% | -0.1393R | -0.2560R |
| `LGB` | 0.5131 | 0.3597 | 0.2279 | -0.0002 | 0.6482 | 0.0037 | `CALIBRATION_UNAVAILABLE` | 37.43% | -0.0926R | -0.2138R |
| `XGB` | 0.5147 | 0.3595 | 0.2279 | -0.0003 | 0.6482 | 0.0020 | `CALIBRATION_UNAVAILABLE` | 36.07% | -0.1165R | -0.2347R |
| `SOFT_VOTE_EQUAL` | 0.5140 | 0.3589 | 0.2278 | +0.0003 | 0.6480 | 0.0012 | `CALIBRATED_POSITIVE_SKILL` | 36.45% | -0.1205R | -0.2344R |
| `OOF_STACKING_META` | 0.4977 | 0.3536 | 0.2282 | -0.0015 | 0.6488 | 0.0023 | `CALIBRATION_UNAVAILABLE` | 36.07% | -0.1046R | -0.2468R |
| `BASE_RATE` | 0.5000 | 0.3511 | 0.2278 | -0.0000 | 0.6481 | 0.0004 | `CALIBRATION_UNAVAILABLE` | 35.31% | -0.1211R | -0.2800R |

**`SOFT_VOTE_EQUAL`** achieved the best Brier Skill Score (`+0.0003`) and LogLoss (`0.6480`). **`OOF_STACKING_META`** (`ROC-AUC 0.4977`, `BSS -0.0015`) did NOT beat simple averaging on correlated near-noise features.
