# Multi-Symbol Trailing-Stop & Min-Hold OOS Tournament Report

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `6179eee`
**Strategy:** `TRAIL_ARM3.0_DIST2.5_MIN24` (`SMA20/50` cross + `SMA200` + `RVOL >= 1.15`, `min_hold=24`, trailing SL armed at `+3.0%` / `2.5%` dist, `SL=3%`, `TP=6%`, `max_hold=96`, conservative next-bar-open **SL-FIRST**)
**Universe Tested:** `20` configs (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `XRPUSDT`, `BNBUSDT` × `H1`/`H4` × `LONG`/`SHORT`)

## Top Exploratory Results (`2 / 20` Passed `OOS n>=10, PF>=1.50, 2× Cum>0`)

| Symbol | TF | Dir | Full `20 bps` (`n`, WR, PF, Cum, DD) | Last-40% OOS `20 bps` | Last-40% OOS `40 bps` (`2×`) | Pass |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`XRPUSDT`** | H1 | `SHORT` | `45`, **`60.0%`**, **`1.538`**, `+25.34%`, **`-9.84%`** | `18`, **`66.67%`**, **`2.393`**, **`+18.96%`**, **`-5.31%`** | `18`, **`61.11%`**, **`2.019`**, **`+14.78%`**, **`-7.57%`** | **`PASS` (Exploratory)** |
| **`SOLUSDT`** | H1 | `SHORT` | `35`, `51.43%`, `1.053`, `+0.82%`, `-18.89%` | `10`, **`70.0%`**, **`1.795`**, `+5.88%`, `-6.30%` | `10`, **`70.0%`**, **`1.490`**, `+3.80%`, `-6.68%` | **`PASS` (Exploratory)** |
| `BNBUSDT` | H4 | `LONG` | `17`, `58.82%`, `1.555`, `+11.87%`, `-7.11%` | `6`, `83.33%`, `4.473`, `+11.32%`, `0.0%` | `6`, `83.33%`, `3.916`, `+10.01%`, `0.0%` | `n<10` (tiny sample) |
| `XRPUSDT` | H4 | `SHORT` | `8`, `75.0%`, `4.367`, `+23.05%`, `-6.30%` | `4`, `75.0%`, `4.449`, `+11.21%`, `0.0%` | `4`, `75.0%`, `4.011`, `+10.35%`, `0.0%` | `n<10` (tiny sample) |
| `ETHUSDT` | H1 | `SHORT` | `35`, `48.57%`, `0.795`, `-11.18%`, `-19.90%` | `11`, `45.45%`, `1.263`, `+3.07%`, `-10.77%` | `11`, `45.45%`, `1.095`, `+0.83%`, `-12.21%` | Fail |
| `BNBUSDT` | H1 | `SHORT` | `33`, `45.45%`, `1.537`, `+18.57%`, `-17.68%` | `16`, `31.25%`, `1.155`, `+2.15%`, `-10.92%` | `16`, `31.25%`, `0.982`, `-1.07%`, `-12.88%` | Fail |

## Honest Caveat & Safety Locks

- All passing configs above are **exploratory historical results** with small OOS sample sizes (`n=18`, `n=10`) — **NOT promoted** and **NOT** certified for real money until validated across `30–100+` independent prospective shadow outcomes.
- Preserved: `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`, `execution_allowed=false` | **No public GitHub push** | **No Phase 61** | **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**.
