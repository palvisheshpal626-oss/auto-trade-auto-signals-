# Cross-Engine Strategy Reconciliation & XRPUSDT Research

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `d612fff`
**Data:** `15,009` real DuckDB `XRPUSDT` H1 bars (`SL=3%`, `TP=6%`, `20 bps` RT cost)

## 1. Cross-Engine Agreement (`XRPUSDT H1 SHORT_ONLY`, `SMA200 + RVOL >= 1.15`)

| Engine / Execution Model | Trades | Win Rate | Profit Factor | Cumulative Return | Max DD |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **VectorBT `1.2.3`** (`fees=0.05%/side`, `slip=0.05%/side`, `SL=3%`, `TP=6%`) | `48` | `45.83%` | `1.383` | `+26.77%` | `-15.93%` |
| **Conservative SL-First Next-Bar-Open** (`cost_rt=20 bps`, `max_hold=96`) | `48` | `45.83%` | `1.458` | `+26.27%` | `-13.22%` |

Agreement: identical `48` trades, identical `45.83%` WR, cumulative return within **`0.50` percentage points** (`+26.77%` vs `+26.27%`).

## 2. `XRPUSDT H1 SHORT_ONLY` Challenger Ablation & 2× Cost Stress

| Variant | Trades | WR | PF | Sum R | Cum Return | Max DD | Exit Breakdown (`SL / TP / SIG`) | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| `FROZEN_BASE_SMA200_RVOL115_20bps` | `48` | `45.83%` | `1.458` | `+8.78 R` | `+26.27%` | `-13.22%` | `12 / 13 / 23` (`34.9h` avg) | `HISTORICALLY_PROMISING` |
| `FROZEN_BASE_2X_COST_40bps` | `48` | `35.42%` | `1.265` | `+5.58 R` | `+14.75%` | `-15.38%` | `12 / 13 / 23` (`34.9h` avg) | Survives `2×` cost stress |
| `FROZEN_BASE_LAST40PCT_OOS_20bps` | `20` | `45.00%` | `1.121` | `+0.80 R` | `+1.64%` | `-12.78%` | `3 / 3 / 14` (`41.2h` avg) | Weak small-sample OOS |
| `CH_ATR_0.5_3.0PCT_20bps` | `44` | **`47.73%`** | **`1.602`** | **`+10.49 R`** | **`+33.02%`** | `-13.24%` | `11 / 13 / 20` (`36.6h` avg) | **Exploratory candidate (not promoted)** |
| `CH_H4_TREND_ALIGNED_20bps` | `41` | `39.02%` | `1.125` | `+2.39 R` | `+4.77%` | `-14.21%` | `12 / 10 / 19` (`34.3h` avg) | **Rejected** (hurts edge) |
| `CH_RSI14_GT30_EXHAUST_GUARD_20bps` | `28` | `42.86%` | `1.117` | `+1.32 R` | `+2.54%` | `-10.83%` | `8 / 6 / 14` (`29.9h` avg) | **Rejected** (hurts edge) |
| `CH_COMBINED_HTF_ATR_RSI_20bps` | `19` | `31.58%` | `0.583` | `-4.39 R` | `-13.16%` | `-20.22%` | `8 / 3 / 8` (`30.1h` avg) | **Rejected** (over-filtered) |

## 3. 10,000-Trial Block-Bootstrap Risk-Normalized Monte Carlo (`FROZEN_BASE`, `20 bps`)

| Risk / Trade | Median Return | P05 Return | P95 Return | P(`< 0%`) | Median Max DD | Worst-5% DD | `P(DD >= 10%)` |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `0.25%` | `+2.02%` | `-1.34%` | `+5.64%` | `16.31%` | `-1.34%` | `-2.72%` | **`0.00%`** |
| `0.50%` | `+4.04%` | `-2.69%` | `+11.54%` | `16.56%` | `-2.68%` | `-5.39%` | **`0.00%`** |
| `1.00%` | `+8.08%` | `-5.43%` | `+24.17%` | `16.96%` | `-5.31%` | `-10.53%` | `6.55%` |

## 4. Failure Forensics Summary

- Almost half of all frozen-base trades (`23/48`, `47.9%`) exit on premature **`SIGNAL_EXIT`** (SMA20/50 whipsaw), vs `12` `SL_HIT` and `13` `TP_HIT`.
- Recent last-40% OOS performance weakened sharply (`PF 1.458 → 1.121`, `SIGNAL_EXIT` jumped to `14/20 = 70%`).
- None of the strategies achieve the mandatory **`60–70%` sustainable win rate** or independent prospective certification yet.

## 5. Additional Cross-Engine Context (Prior Verified `d612fff`)

- **NautilusTrader `1.221.0` OCO Bracket (`BTCUSDT-PERP.BINANCE`, `2,000` H4 bars):** `28` brackets (`56 FILLED`, `28 CANCELED`), `10,000.00 → 9,730.3411 USDT` (`-2.6966%`, OHLCV only).
- **Qlib `0.9.7` Multi-Day D1 Study:** All horizons (`1d`/`3d`/`5d`/`7d`) remained gross negative (`-10.84%` to `-30.44%`) → rejected.
- **PySR `ETHUSDT H1` Non-Overlapping Audit (`626` windows):** `corr=-0.03073`, mean net `-0.1081%` → rejected.
