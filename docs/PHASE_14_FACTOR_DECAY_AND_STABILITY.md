# Phase 14 — Factor Rank IC Decay Curve (`BTCUSDT H1`)
> **Execution Safety Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY` | `auto_promotion_applied = false` | `execution_allowed = false` | `min_reward_risk = 1.80`
> **Engine:** `cf-quant-lab-v14.0.0` | **Generated:** `2026-12-25T04:58:46.658420+00:00` | **Verdict:** **`NOT_READY_FOR_LIVE`** | **80% Target:** **`TARGET_NOT_ACHIEVED`**

| Factor | h1 | h3 | h5 | h10 | h20 |
|---|---|---|---|---|---|
| `mom_1` | -0.02645 | -0.03480 | -0.02782 | -0.01771 | -0.00563 |
| `mom_5` | -0.04220 | -0.04716 | -0.03547 | -0.01808 | -0.00564 |
| `mom_12` | -0.01940 | -0.02407 | -0.02138 | -0.00932 | -0.00422 |
| `mom_24` | -0.02187 | -0.02820 | -0.02281 | -0.02260 | -0.00647 |
| `rev_z20` | +0.03028 | +0.03643 | +0.03187 | +0.01862 | +0.00430 |
| `vol_atr_pct` | -0.00816 | -0.00734 | -0.01449 | -0.02768 | -0.04437 |
| `vol_ratio` | -0.00592 | -0.00399 | -0.00707 | -0.02723 | -0.05407 |
| `rvol_20` | +0.01015 | +0.02150 | +0.02967 | +0.02261 | +0.01812 |
| `er_20` | -0.00759 | -0.00311 | -0.00378 | -0.00646 | -0.01805 |
| `body_ratio` | -0.02897 | -0.03273 | -0.02741 | -0.01651 | -0.00707 |

Short-horizon reversal dominates raw BTCUSDT H1 returns (`mom_5 h3 = -0.04716`, `rev_z20 h3 = +0.03643`).
