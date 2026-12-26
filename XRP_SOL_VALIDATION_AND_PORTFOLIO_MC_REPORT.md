# XRP & SOL Frozen Candidates — Net R:R, Correlation & 10k Monte Carlo Report

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `0bc94c2`
**Registry:** `research_candidates_frozen.json`

## 1. Frozen Strategy SHA-256 Hashes

- **`CAND_A_XRP_H1_SHORT_TRAIL`:** `64c966c24ec325b3c6e623b04636adf9b9382a5a41ef499f05f2276bfb5a20b1`
- **`CAND_B_SOL_H1_SHORT_TRAIL`:** `d71553541c0d37795d78cd4a743c654dfc9ea0b6b5b7a37031e01e2ff88914d2`

## 2. Exact Net Reward-to-Risk Audit (`SL=3%`, `TP=6%`, Gross `2.00`)

| Cost Scenario | Round-Trip Cost | Net Win % | Net Loss % | Net R:R | Passes `≥ 1.80`? |
| :--- | ---: | ---: | ---: | ---: | :--- |
| `1x_20bps` | `20 bps` | `5.80%` | `3.20%` | **`1.8125`** | **YES (barely)** |
| `1x_plus_2d_fund_23bps` | `23 bps` | `5.77%` | `3.23%` | **`1.7864`** | **NO** |
| `1.5x_30bps` | `30 bps` | `5.70%` | `3.30%` | **`1.7273`** | **NO** |
| `2x_40bps` | `40 bps` | `5.60%` | `3.40%` | **`1.6471`** | **NO** |

## 3. Portfolio Correlation & Overlap Warning

- Aligned H1 return correlation (`15,008` bars): **`0.8010`**.
- Simultaneous `SHORT` overlap: **`15 / 45` (`33.33%`)** of `XRPUSDT` trades overlap with `SOLUSDT` `SHORT` trades. **Do NOT treat XRP + SOL as independent bets.**

## 4. 10,000-Trial Block-Bootstrap Risk-Normalized Monte Carlo

| Stream | Risk % | Median Ret | P05 Ret | `P(< 0%)` | Median Max DD | Worst-5% DD | `P(DD ≥ 10%)` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `XRP` (`45`) | `0.25%` | `+1.95%` | `-0.76%` | `11.36%` | `-1.01%` | `-2.03%` | **`0.000%`** |
| `XRP` (`45`) | `0.50%` | `+3.92%` | `-1.53%` | `11.50%` | `-2.01%` | `-4.03%` | **`0.000%`** |
| `XRP` (`45`) | `0.75%` | `+5.89%` | `-2.32%` | `11.71%` | `-3.01%` | `-6.00%` | `0.130%` |
| `XRP` (`45`) | `1.00%` | `+7.87%` | `-3.14%` | `11.87%` | `-4.01%` | `-7.93%` | `1.210%` |
| `SOL` (`35`) | `0.25%` | **`-0.24%`** | `-2.43%` | **`56.83%`** | `-1.48%` | `-2.96%` | `0.000%` |
| `SOL` (`35`) | `0.50%` | **`-0.51%`** | `-4.83%` | **`57.17%`** | `-2.95%` | `-5.85%` | `0.010%` |
| `SOL` (`35`) | `0.75%` | **`-0.80%`** | `-7.20%` | **`57.59%`** | `-4.40%` | `-8.67%` | `1.800%` |
| `SOL` (`35`) | `1.00%` | **`-1.11%`** | `-9.53%` | **`57.90%`** | `-5.85%` | `-11.41%` | `10.260%` |
| `Combined` (`80`) | `0.50%` | `+4.47%` | `-3.60%` | `18.40%` | `-3.51%` | `-6.97%` | `0.390%` |
| `Combined` (`80`) | `1.00%` | `+8.91%` | `-7.25%` | `18.86%` | `-6.93%` | `-13.53%` | `18.910%` |

## 5. Live Stage B Progress (`6179eee` Verified Climbing!)

- `liquid_fresh_6h`: **`8 → 18 / 122` (`6.61% → 14.75%`)**
- `liquid_fresh_6m`: **`3 → 13 / 122`**
- `liquid_missing`: **`29 → 25`**
- `total_analyzed`: **`473 → 481`**

## 6. Verdict & Immutable Safety Locks

- **`CAND_A` (`XRPUSDT H1 SHORT`):** Strongest exploratory candidate, but `net R:R` drops below `1.80` once funding (`23 bps`+) or `1.5×` cost stress applies. **NOT promoted.**
- **`CAND_B` (`SOLUSDT H1 SHORT`):** Negative full-sample 10k MC median (`56.8–57.9%` chance of loss). **Rejected for promotion.**
- **Safety locks preserved:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`, `execution_allowed=false` | **No public GitHub push** | **No Phase 61** | **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**.
