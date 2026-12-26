# XRP & SOL Top-K Net-Positive Probability Cost Stress Report

**Date (UTC):** `2026-12-26T17:02:00+00:00`
**Method:** 3-way purged chronological split (`train=50%`, `val=25%`, `eval=25%`, `purge=48h`), target = `gross_ret - 20 bps > 0` (`SHORT`, `SL=3%`, `TP=6%`, `48h` horizon). Threshold selected **strictly on validation partition** and evaluated on **non-overlapping 48h-spaced trades** in untouched eval partition.
**Status:** `EXPLORATORY_RESEARCH_ONLY` (`n < 100` independent sample gate). No automatic promotion.

## XRPUSDT SHORT — Top 5% (`n=27`, `net_pos_auc=0.6099`, `net_pos_bss_raw=+0.02113`)

| Cost Mult | RT bps | WR % | Wilson 95% CI | Mean Net bps | PF | Cum % | Max DD % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `1.0x` | `20` | `59.26%` | `[40.73, 75.49]` | `+123.55` | `2.309` | `+37.17%` | `-8.23%` |
| `1.5x` | `30` | `59.26%` | `[40.73, 75.49]` | `+113.55` | `2.154` | `+33.56%` | `-8.51%` |
| `2.0x` | `40` | `59.26%` | `[40.73, 75.49]` | `+103.55` | `2.010` | `+30.03%` | `-8.79%` |
| `3.0x` | `60` | `55.56%` | `[37.31, 72.41]` | `+83.55` | `1.750` | `+23.25%` | `-9.36%` |

## XRPUSDT SHORT — Top 10% (`n=34`) & Top 20% (`n=43`)

| Bucket | Cost Mult | WR % | Wilson 95% CI | Mean Net bps | PF | Cum % | Max DD % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Top 10% | `1.0x` | `55.88%` | `[39.45, 71.12]` | `+81.77` | `1.778` | `+29.42%` | `-8.90%` |
| Top 10% | `2.0x` | `55.88%` | `[39.45, 71.12]` | `+61.77` | `1.542` | `+20.96%` | `-10.54%` |
| Top 20% | `1.0x` | `58.14%` | `[43.33, 71.62]` | `+65.13` | `1.600` | `+29.23%` | `-11.60%` |
| Top 20% | `2.0x` | `55.81%` | `[41.11, 69.57]` | `+45.13` | `1.385` | `+18.62%` | `-12.85%` |

## SOLUSDT SHORT — Top 20% (`n=37`)

| Cost Mult | RT bps | WR % | Wilson 95% CI | Mean Net bps | PF | Cum % | Max DD % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `1.0x` | `20` | `54.05%` | `[38.38, 68.96]` | `+108.19` | `1.938` | `+45.15%` | `-16.01%` |
| `2.0x` | `40` | `51.35%` | `[35.89, 66.55]` | `+88.19` | `1.707` | `+34.88%` | `-17.54%` |
| `3.0x` | `60` | `48.65%` | `[33.45, 64.11]` | `+68.19` | `1.505` | `+25.32%` | `-19.18%` |

## Safety Locks
`shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false` | **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`**
