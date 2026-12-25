# Phase 17 — MTF Ablation

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


Comparison of `H1` vs `H4` pooled OOS performance:

| TF | Trades | WR | Net E[R] | Gross E[R] | Avg Cost (R) | Max DD (R) |
| --- | --- | --- | --- | --- | --- | --- |
| H1 | 8668 | 32.26% | -0.0748 | 0.0617 | 0.1365 | 696.446 |
| H4 | 2981 | 31.63% | -0.0405 | 0.0425 | 0.083 | 148.25 |

`H4` reduced average transaction cost drag (`0.083R` vs `0.1365R` on `H1`) but remained net negative (`-0.0405R`).
