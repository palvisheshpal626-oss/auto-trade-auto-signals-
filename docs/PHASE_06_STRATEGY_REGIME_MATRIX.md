# Phase 06 — Strategy-Regime Suitability Matrix
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `is_win_probability = false` | `execution_allowed = false`
> **Engine Version:** `cf-causal-regime-v6.0.0` | **Generated:** `2026-12-25T04:23:04.601374+00:00` | **Final Verdict:** `NOT_READY_FOR_LIVE`


Empirical breakout performance (`n=3,961`, 5 majors × H1/H4, `15 bps` 1x cost):
| Regime | N | WR% | E[R] | PF | Total R | Max DD |
|---|---|---|---|---|---|---|
| `CHOPPY_WHIPSAW` | 20 | 35.00% | -0.0860R | 0.882 | -1.72R | 10.19R |
| `CONFLICTED_REGIME` | 51 | 35.29% | -0.0654R | 0.904 | -3.34R | 13.44R |
| `EXTREME_VOLATILITY_EXPANSION` | 230 | 40.53% | +0.1234R | 1.202 | +28.39R | 15.72R |
| `OUT_OF_DISTRIBUTION_STRESS` | 561 | 37.12% | -0.0021R | 0.997 | -1.19R | 41.06R |
| `RANGING_ACCUMULATION_OR_BALANCE` | 69 | 36.76% | -0.0888R | 0.876 | -6.13R | 13.82R |
| `STRONG_TREND_DOWN` | 382 | 32.55% | -0.1358R | 0.812 | -51.87R | 64.72R |
| `STRONG_TREND_UP` | 447 | 34.30% | -0.1027R | 0.860 | -45.90R | 74.92R |
| `TRANSITION_REVERSAL_WATCH` | 30 | 36.67% | -0.0720R | 0.892 | -2.16R | 11.57R |
| `TREND_DOWN` | 417 | 33.57% | -0.1294R | 0.823 | -53.98R | 75.51R |
| `TREND_UP` | 445 | 32.81% | -0.1586R | 0.784 | -70.57R | 70.57R |
| `UNCERTAIN` | 957 | 37.58% | -0.0472R | 0.931 | -45.14R | 89.96R |
| `VOLATILITY_COMPRESSION` | 352 | 35.23% | -0.1424R | 0.813 | -50.12R | 67.59R |

Key finding: Naive 20-bar breakouts performed **positively only in `EXTREME_VOLATILITY_EXPANSION`** (`+0.1234R`, `PF 1.202`, `n=230`), while losing inside already-established `TREND_UP` (`-0.1586R`) and `TREND_DOWN` (`-0.1294R`) regimes.
