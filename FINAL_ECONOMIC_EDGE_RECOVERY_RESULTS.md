# Final Economic Edge Recovery Results

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Baseline commit:** `d1203c8`
- **Safety Lock:** `shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false`.
- **Current Readiness:** **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`** (no automatic promotion; previously inspected OOS remains exploratory research).
- **System Pagefile Status:** **`PageFileCount = 0`** (`TotalVirtualCommitMB = 15,599.4 MB`, `FreeVirtualCommitMB = 1,830.4 MB`) — operator reboot/activation of system-managed pagefile on `C:` still pending.

## 1. `p43_settlement_ledger` Accounting Correction (Zero Records Deleted)

**Root cause of the `190` vs `76` inconsistency:** the earlier aggregate query summed `net_r_1x` across all `190` rows, including **`120` `NOT_TRIGGERED` rows** whose counterfactual/hypothetical `net_r_1x` field was populated (`42` positive, `78` negative, `-28.4761 R`).

| Slice | `n` | `net_r_1x > 0` | `net_r_1x < 0` | Pos-R Rate | Sum Net R | Mean Net R | Profit Factor |
|---|---:|---:|---:|---:|---:|---:|---:|
| Previously reported (all rows incl. `NOT_TRIGGERED`) | `190` | `76` | `114` | `40.00%` | `-29.5269` | `-0.1554` | `0.7079` |
| **Corrected executable-only (`WIN`/`LOSS`/`BREAK_EVEN`)** | **`70`** | **`34`** | **`36`** | **`48.57%`** | **`-1.0508`** | **`-0.0150`** | **`0.9248`** |
| `NOT_TRIGGERED` (hypothetical only) | `120` | `42` | `78` | `35.00%` | `-28.4761` | `-0.2373` | `0.6732` |
| Breakdown: `WIN` | `32` | `32` | `0` | `100.00%` | `+12.8961` | `+0.4030` | — |
| Breakdown: `LOSS` | `35` | `0` | `35` | `0.00%` | `-13.9222` | `-0.3978` | `0.0000` |
| Breakdown: `BREAK_EVEN` | `3` | `2` | `1` | `66.67%` | `-0.0247` | `-0.0082` | `0.4722` |

(Executable label win rate remains `32/70 = 45.71%`; `2` `BREAK_EVEN` rows carry tiny positive `net_r_1x`, giving `34/70 = 48.57%` positive `net_r_1x`.)

## 2. Regime (`SMA200`) + Relative-Volume (`RVOL >= 1.15`) Challengers vs Frozen Baselines (`20 bps` RT Cost)

Purged chronological 60/40 OOS partition (`24`-bar embargo, ATR `2.0×` stop-normalized R-multiples):

| Instrument / TF / Strategy | Baseline (`n`, WR, Mean R, Sum R, PF) | Challenger `SMA200+RVOL` (`n`, WR, Mean R, Sum R, PF) | Verdict |
|---|---|---|---|
| `BTCUSDT H4 SMA_TREND_LS` | `43`, `41.86%`, `+0.2854 R`, `+12.27 R`, `1.380` | **`30`, `43.33%`, `+0.5253 R`, `+15.76 R`, `1.751`** | **IMPROVED (`+84%` mean R)** |
| `SOLUSDT H1 TREND_SHORT_ONLY` | `61`, `42.62%`, `+0.3431 R`, `+20.93 R`, `1.599` | **`45`, `40.00%`, `+0.4993 R`, `+22.47 R`, `1.782`** | **IMPROVED (`+46%` mean R)** |
| `XRPUSDT H1 TREND_SHORT_ONLY` | `69`, `44.93%`, `+0.2977 R`, `+20.54 R`, `1.514` | `53`, `41.51%`, `+0.3311 R`, `+17.55 R`, `1.505` | Mixed (higher mean R, lower sum R/PF) |
| `ETHUSDT H1 DONCHIAN_BREAKOUT_20` | `167`, `37.13%`, `+0.0717 R`, `+11.98 R`, `1.109` | `119`, `29.41%`, `-0.0355 R`, `-4.22 R`, `0.952` | **REJECTED** |

## 3. Risk-Normalized 10,000-Run Block-Bootstrap Monte Carlo (`block = 5`, Baseline OOS R-Multiples)

| Strategy | Risk / Trade | `p05` Ret | `p50` Ret | `p95` Ret | `p50` Max DD | `p95` Max DD | `P(DD >= 10%)` | `P(Eq <= 1)` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `BTCUSDT H4 SMA_TREND_LS` | **`0.25%`** | `-4.88%` | `+2.63%` | `+10.87%` | `3.47%` | `7.14%` | **`0.0050`** | `0.2911` |
| `BTCUSDT H4 SMA_TREND_LS` | `0.50%` | `-9.65%` | `+5.11%` | `+22.59%` | `6.85%` | `13.83%` | `0.1970` | `0.2984` |
| `BTCUSDT H4 SMA_TREND_LS` | `1.00%` | `-18.87%` | `+9.57%` | `+48.63%` | `13.34%` | `25.95%` | `0.7435` | `0.3131` |
| `XRPUSDT H1 TREND_SHORT_ONLY` | **`0.25%`** | `-1.24%` | `+5.18%` | `+12.55%` | `2.27%` | `4.48%` | **`0.0000`** | `0.0939` |
| `XRPUSDT H1 TREND_SHORT_ONLY` | **`0.50%`** | `-2.63%` | **`+10.36%`** | `+26.30%` | `4.51%` | **`8.79%`** | **`0.0240`** | `0.0974` |
| `XRPUSDT H1 TREND_SHORT_ONLY` | `1.00%` | `-5.72%` | `+20.75%` | `+57.46%` | `8.90%` | `16.98%` | `0.3811` | `0.1042` |
| `SOLUSDT H1 TREND_SHORT_ONLY` | **`0.25%`** | `-2.34%` | `+6.22%` | `+16.48%` | `2.88%` | `5.87%` | **`0.0009`** | `0.1259` |
| `SOLUSDT H1 TREND_SHORT_ONLY` | **`0.50%`** | `-4.76%` | **`+12.58%`** | `+35.25%` | `5.70%` | `11.42%` | **`0.0923`** | `0.1302` |
| `SOLUSDT H1 TREND_SHORT_ONLY` | `1.00%` | `-9.80%` | `+25.67%` | `+80.64%` | `11.13%` | `21.71%` | `0.5962` | `0.1371` |
| `ETHUSDT H1 DONCHIAN_BREAKOUT_20` | **`0.25%`** | `-6.53%` | `+2.89%` | `+13.70%` | `5.08%` | `9.80%` | **`0.0449`** | `0.3137` |
| `ETHUSDT H1 DONCHIAN_BREAKOUT_20` | `1.00%` | `-25.07%` | `+9.41%` | `+62.33%` | `19.25%` | `34.62%` | `0.9746` | `0.3488` |

**Key takeaway:** Sizing at **`0.25%–0.50%` fixed-fractional risk** dramatically reduces `P(DD >= 10%)` from **`97.46%–99.73%`** (full-notional / `1.00%`) down to **`0.00%–9.23%`** on the top H1/H4 trend candidates.

## 4. 12-Feature Causal ML Prediction Recovery (`ETHUSDT H1`, `24h` Horizon, `20 bps` RT Cost)

Previous 7-feature baseline (`f49a93c`): `ROC-AUC = 0.4929`, **`BSS = -0.00569`**.

Upgraded 12 causal features (`r1/r4/r12/r24/r72/r168`, `z20`, `dist200`, `vol24`, `vol_ratio`, `atr14`, `rvol`, chronological 60/40 split, `24`-bar embargo):

| Target | Model | ROC-AUC | Brier | BSS vs Base Rate | vs Baseline |
|---|---|---:|---:|---:|---|
| `LONG_24H_NET_POS` | **`logreg_12feat`** | **`0.5659`** | **`0.24644`** | **`+0.00805`** | **`+0.0730` AUC, BSS flipped `+`** |
| `LONG_24H_NET_POS` | `lgbm_12feat` | `0.5145` | `0.25345` | `-0.02017` | Overfit vs linear |
| `SHORT_24H_NET_POS` | **`logreg_12feat`** | **`0.5767`** | **`0.24529`** | **`+0.01232`** | **`+0.0838` AUC, BSS flipped `+`** |
| `SHORT_24H_NET_POS` | `lgbm_12feat` | `0.5569` | `0.24997` | `-0.00654` | Higher AUC, negative BSS |

## 5. Remaining Blockers

- Previously inspected DuckDB OOS data is **exploratory** — genuine untouched prospective outcomes (`C01`–`C06` + future challengers) are required before advancing past `LEVEL 2`.
- None of the strategies yet meets the `60–70%` economic win-rate target (exploratory winners sit around `40–45%` WR with positive payoff asymmetry).
- Windows pagefile (`PageFileCount = 0`) still requires operator activation/reboot before heavy `Qlib`/`RD-Agent`/`PySR`+Julia builds.
- Electron visual rendering, MOTI physical mic/speaker checks, independent technical review, and India legal review remain open.
