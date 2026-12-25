# Phase 28 Information Coefficient

**Engine Version:** `cf-alpha-discovery-v28.0.0`
**Generated (UTC):** `2026-12-25T12:13:10.077117+00:00`
**Factor-Horizon Tests:** **`30`** | **BH-FDR Significant (`q<=0.05`):** **`12`** | **Elapsed:** **`0.6s`**
**Best Raw Factor:** **`EMA_GAP (24h)`** (Spearman IC `-0.03776`, `q=0.00012`)
**Safety Lock:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`** | **60/70/80% Targets:** **`TARGET_NOT_ACHIEVED`**
**Phase 29:** Not started automatically.


## All 30 Factor-Horizon Tests (`14,999` Synchronized H1 Bars)
| Factor | Family | Horizon | Expression | Spearman IC | FDR q | Sig |
| --- | --- | --- | --- | --- | --- | --- |
| MOM_6H | MOMENTUM | 6h | `ret6` | -0.02925 | 0.00219 | True |
| MOM_6H | MOMENTUM | 12h | `ret6` | -0.00884 | 0.40038 | False |
| MOM_6H | MOMENTUM | 24h | `ret6` | 0.00247 | 0.789444 | False |
| REV_1H | MEAN_REVERSION | 6h | `neg(ret1)` | 0.02733 | 0.003131 | True |
| REV_1H | MEAN_REVERSION | 12h | `neg(ret1)` | 0.0145 | 0.143498 | False |
| REV_1H | MEAN_REVERSION | 24h | `neg(ret1)` | 0.00495 | 0.607099 | False |
| REV_24H | MEAN_REVERSION | 6h | `neg(ret24)` | 0.02155 | 0.023065 | True |
| REV_24H | MEAN_REVERSION | 12h | `neg(ret24)` | 0.01288 | 0.197612 | False |
| REV_24H | MEAN_REVERSION | 24h | `neg(ret24)` | 0.00494 | 0.607099 | False |
| EMA_GAP | TREND | 6h | `ema_gap` | -0.03051 | 0.00219 | True |
| EMA_GAP | TREND | 12h | `ema_gap` | -0.02915 | 0.00219 | True |
| EMA_GAP | TREND | 24h | `ema_gap` | -0.03776 | 0.00012 | True |
| RSI_DEV | MEAN_REVERSION | 6h | `neg(rsi_dev)` | 0.02877 | 0.00219 | True |
| RSI_DEV | MEAN_REVERSION | 12h | `neg(rsi_dev)` | 0.01162 | 0.246008 | False |
| RSI_DEV | MEAN_REVERSION | 24h | `neg(rsi_dev)` | 0.00618 | 0.607099 | False |
| VOL_ADJ_MOM | INTERACTION | 6h | `pdiv(ret6, add(rng_pct, 0.1))` | -0.02653 | 0.003943 | True |
| VOL_ADJ_MOM | INTERACTION | 12h | `pdiv(ret6, add(rng_pct, 0.1))` | -0.00577 | 0.607099 | False |
| VOL_ADJ_MOM | INTERACTION | 24h | `pdiv(ret6, add(rng_pct, 0.1))` | 0.00536 | 0.607099 | False |
| VOL_SURGE_DIR | VOLUME | 6h | `mul(body_pos, rvol)` | -0.02473 | 0.007515 | True |
| VOL_SURGE_DIR | VOLUME | 12h | `mul(body_pos, rvol)` | -0.0147 | 0.143498 | False |
| VOL_SURGE_DIR | VOLUME | 24h | `mul(body_pos, rvol)` | -0.00081 | 0.920925 | False |
| BTC_ETH_SPREAD | CROSS_MARKET | 6h | `sub(ret6, eret6)` | 0.00569 | 0.607099 | False |
| BTC_ETH_SPREAD | CROSS_MARKET | 12h | `sub(ret6, eret6)` | 0.01992 | 0.037357 | True |
| BTC_ETH_SPREAD | CROSS_MARKET | 24h | `sub(ret6, eret6)` | 0.02996 | 0.00219 | True |
| MOM_ACCEL | MOMENTUM | 6h | `sub(ret6, mul(ret1, 6.0))` | 0.01637 | 0.104965 | False |
| MOM_ACCEL | MOMENTUM | 12h | `sub(ret6, mul(ret1, 6.0))` | 0.01277 | 0.197612 | False |
| MOM_ACCEL | MOMENTUM | 24h | `sub(ret6, mul(ret1, 6.0))` | 0.0107 | 0.287062 | False |
| RANGE_REV | INTERACTION | 6h | `mul(neg(ret1), rng_pct)` | 0.02807 | 0.00258 | True |
| RANGE_REV | INTERACTION | 12h | `mul(neg(ret1), rng_pct)` | 0.01523 | 0.134434 | False |
| RANGE_REV | INTERACTION | 24h | `mul(neg(ret1), rng_pct)` | 0.00398 | 0.671798 | False |
