# Final High-Precision Economic Validation

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Baseline commit:** `cb37a06`
- **Safety Lock:** `shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false`.
- **Final Readiness:** **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`NO_VALIDATED_ECONOMIC_EDGE`** | **`CALIBRATED_PROBABILITY_UNAVAILABLE`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**.

## 1. Accounting Regression Guard Added

Added [test_p43_executable_accounting_guard.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_p43_executable_accounting_guard.py):
- Asserts `p43_settlement_ledger` strictly separates executable outcomes (`n=70`, `sum_net_r ≈ -1.0508`, `PF ≈ 0.9248`) from `NOT_TRIGGERED` hypothetical rows (`n=120`).
- Asserts `duplicate_predictions == 0` and `duplicate_open_fills_same_symbol == 0` on live SQLite.

## 2. True Executable Bar-by-Bar SL-First Backtest (`20 bps` RT Cost, `SL = 2.0×ATR14`, `TP = 2.0R`, `max_hold = 48 bars`)

Replaces close-to-close ATR-scaled R approximations with **causal next-bar `open[i]` entry and conservative intrabar `SL-FIRST` ambiguity handling**:

| Challenger ID | Config SHA-256 | Trades | Exits (`SL / TP / TIME`) | WR | Mean R | Sum R | PF | Status |
|---|---|---:|---|---:|---:|---:|---:|---|
| `CH_BTC_H4_SMA_LS_FILT` | `84b5f2ba451d5b8cad779e386dd81b9974b4c43203d059aa8e2ae5cbda99c8ee` | `82` | `49 / 26 / 7` | `37.80%` | `-0.0080` | `-0.66 R` | `0.988` | **`FAILED_VALIDATION`** |
| `CH_SOL_H1_SHORT_FILT` | `7da2266bca1bd9ae5c0cf4c8a637e7993d525b16a18ac157593b6a6dd3fc2ca3` | `146` | `81 / 48 / 17` | `39.73%` | `+0.0280` | `+4.08 R` | `1.045` | `HISTORICALLY_PROMISING` (weak, `PF < 1.50`) |
| **`CH_XRP_H1_SHORT_BASE`** | `d685d04521540ec32d8ccd239dc85620d85a897a11977c71d4a02cfb45dbad7f` | **`190`** | `98 / 65 / 27` | **`44.21%`** | **`+0.1123`** | **`+21.33 R`** | **`1.188`** | **`HISTORICALLY_PROMISING` (`PF < 1.50`)** |
| `CH_XRP_H1_SHORT_FILT` | `dac7d3a9cca9f9ed6972fb2586b3ca58f0f16807208224c1c7e7c7592b2f5761` | `148` | `83 / 48 / 17` | `39.86%` | `+0.0144` | `+2.13 R` | `1.022` | `FAILED_VALIDATION` (filter degraded PF) |

**Key finding:** Close-to-close ATR-scaled R overstated profitability substantially. Under true conservative SL-first execution at `20 bps` RT cost, **`CH_BTC_H4_SMA_LS_FILT` dropped from `PF 1.751` → `0.988`**, and even the best genuine challenger (`CH_XRP_H1_SHORT_BASE`) dropped to **`PF 1.188`** (well below the mandatory `PF >= 1.50` and `60–70%` WR gates).

## 3. Risk-Normalized 10,000-Run Block-Bootstrap Monte Carlo on Executable Challenger R-Multiples

| Challenger | Risk / Trade | `p05` Ret | `p50` Ret | `p95` Ret | `p50` Max DD | `p95` Max DD | `P(DD >= 10%)` | `P(Below Start)` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `CH_BTC_H4_SMA_LS_FILT` | `0.25%` | `-5.14%` | `+0.04%` | `+5.68%` | `3.32%` | `6.54%` | `0.0005` | `0.4953` |
| `CH_BTC_H4_SMA_LS_FILT` | `1.00%` | `-19.46%` | `-0.42%` | `+23.90%` | `12.83%` | `24.01%` | `0.7188` | `0.5114` |
| `CH_SOL_H1_SHORT_FILT` | `0.25%` | `-5.08%` | `+1.59%` | `+8.77%` | `3.78%` | `7.52%` | `0.0067` | `0.3509` |
| `CH_SOL_H1_SHORT_FILT` | `1.00%` | `-19.62%` | `+5.41%` | `+38.46%` | `14.54%` | `27.31%` | `0.8342` | `0.3745` |
| **`CH_XRP_H1_SHORT_BASE`** | **`0.25%`** | `-1.93%` | **`+5.41%`** | `+13.29%` | `3.14%` | `6.04%` | **`0.0014`** | **`0.1114`** |
| **`CH_XRP_H1_SHORT_BASE`** | `0.50%` | `-4.04%` | `+10.86%` | `+28.03%` | `6.22%` | `11.77%` | `0.1049` | `0.1164` |
| `CH_XRP_H1_SHORT_BASE` | `1.00%` | `-8.70%` | `+21.77%` | `+62.33%` | `12.18%` | `22.48%` | `0.7196` | `0.1258` |
| `CH_XRP_H1_SHORT_FILT` | `0.25%` | `-5.87%` | `+0.65%` | `+7.89%` | `4.11%` | `8.05%` | `0.0101` | `0.4384` |

## 4. Regression & System Status

- **40 deterministic pytest suites:** **`199 passed in 6.08s`** (includes new `test_p43_executable_accounting_guard.py`).
- **Windows pagefile:** `PageFileCount = 0` (`OPERATOR_VERIFICATION_REQUIRED`).
- **Prospective campaigns:** `C01`–`C06` frozen & running (`PENDING_REAL_ELAPSED_TIME`, `0` closed live settlements).
- **External reviews / hardware:** Electron visual rendering, MOTI physical mic/speaker, independent technical review, and India legal review remain `OPERATOR_VERIFICATION_REQUIRED`.
