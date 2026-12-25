# Phase 12 — 3-Way Chronological Calibration Ablation (Murphy Decomposition)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-calibration-v12.0.0` | **Generated:** `2026-12-25T04:48:21.122580+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

### LONG (`n_train=9107`, `n_cal=3276`, `n_eval=4104`)
| Method | Brier | BSS | LogLoss | ECE | MCE | Reliability | Resolution | Status |
|---|---|---|---|---|---|---|---|---|
| `uncalibrated` | 0.2186 | +0.0003 | 0.6291 | 0.0323 | 0.8213 | 0.0014 | 0.0006 | `VALIDATED_RESEARCH` |
| `base_rate` | 0.2187 | +0.0000 | 0.6292 | 0.0285 | 0.0285 | 0.0008 | 0.0000 | `NEGATIVE_BRIER_SKILL` |
| `platt` | 0.2183 | +0.0015 | 0.6285 | 0.0256 | 0.0256 | 0.0007 | 0.0000 | `VALIDATED_RESEARCH` |
| `isotonic` | 0.2189 | -0.0010 | 0.6379 | 0.0285 | 0.4247 | 0.0014 | 0.0001 | `NEGATIVE_BRIER_SKILL` |

### SHORT (`n_train=9107`, `n_cal=3276`, `n_eval=4104`)
| Method | Brier | BSS | LogLoss | ECE | MCE | Reliability | Resolution | Status |
|---|---|---|---|---|---|---|---|---|
| `uncalibrated` | 0.2342 | -0.0027 | 0.6612 | 0.0347 | 0.0872 | 0.0015 | 0.0001 | `NEGATIVE_BRIER_SKILL` |
| `base_rate` | 0.2335 | +0.0000 | 0.6599 | 0.0145 | 0.0145 | 0.0002 | 0.0000 | `NEGATIVE_BRIER_SKILL` |
| `platt` | 0.2334 | +0.0006 | 0.6595 | 0.0164 | 0.1616 | 0.0004 | 0.0001 | `VALIDATED_RESEARCH` |
| `isotonic` | 0.2374 | -0.0166 | 0.6797 | 0.0417 | 0.7177 | 0.0050 | 0.0002 | `NEGATIVE_BRIER_SKILL` |

### POOLED (`n_train=18214`, `n_cal=6588`, `n_eval=8244`)
| Method | Brier | BSS | LogLoss | ECE | MCE | Reliability | Resolution | Status |
|---|---|---|---|---|---|---|---|---|
| `uncalibrated` | 0.2262 | +0.0004 | 0.6448 | 0.0061 | 0.0384 | 0.0000 | 0.0000 | `VALIDATED_RESEARCH` |
| `base_rate` | 0.2263 | +0.0000 | 0.6450 | 0.0069 | 0.0069 | 0.0000 | 0.0000 | `NEGATIVE_BRIER_SKILL` |
| `platt` | 0.2262 | +0.0005 | 0.6448 | 0.0053 | 0.0057 | 0.0000 | 0.0000 | `VALIDATED_RESEARCH` |
| `isotonic` | 0.2265 | -0.0010 | 0.6455 | 0.0063 | 0.8657 | 0.0003 | 0.0001 | `NEGATIVE_BRIER_SKILL` |

**Key Murphy decomposition finding:** `PLATT_SCALING` beat `UNCALIBRATED` and `ISOTONIC_REGRESSION` on all 3 splits, primarily by shrinking predictions toward the base rate (`resolution ≈ 0.0000`). `ISOTONIC_REGRESSION` overfit severely (`MCE 0.42–0.87`, `NEGATIVE_BRIER_SKILL`).
