# MASTER RISK AND DRAWDOWN REPORT

**Generated:** 2026-12-23 UTC  
**Safety Status:** `MT5_LIVE = DISABLED` | `live_trading_enabled = false` | `adapter_capability = DATA_ONLY`

## 1. Realized & Settled Drawdown Profile (Full Economic Reconciliation)

| Cohort | `n` | Expectancy (net R) | Profit Factor | Total net R | Max Drawdown (R) |
|---|---:|---:|---:|---:|---:|
| Original TP2/SL-only (`cf_signals`) | 25 | `-0.2485R` | 0.694 | `-6.2115R` | `15.6922R` |
| Settled Expired `M15` — 4h TTL (`1.0x` cost) | 190 | `-0.1554R` | 0.708 | `-29.5269R` | `38.4130R` |
| Settled Expired `M15` — 4h TTL (`2.0x` cost) | 190 | `-0.2793R` | 0.544 | `-53.0754R` | `60.4977R` |
| **Combined Full Economic (`n=215`)** | **215** | **`-0.1662R`** | **0.706** | **`-35.7384R`** | **`48.3609R`** |

## 2. Tail Risk & Correlation Concentration

- **Prior 5-asset H1 basket audit:** `avg_pairwise_corr = 0.3449`, **`max_pairwise_corr = 0.8988`**, `VaR95 = -0.853%`, `CVaR95 = -1.409%`, `CVaR99 = -2.445%`, `excess_kurtosis = 5.512` (fat-tailed).
- **Clustered Altcoin Exposure:** Live `M15` worker emitted `190` expired signals across `125` symbols in a ~5-hour window (`2026-12-23T04:45Z`–`10:00Z`). During a market-wide reversal, simultaneously open altcoin signals behave like a single leveraged beta bet — directly amplifying drawdown to `48.3609R`.

## 3. Historical Broker / Execution Integrity Check

Verified untouched before and after Master Directive execution:
- `mt5_synced_deals`: `27`
- `m19_trades`: `16`
- `m19_orders`: `28`
- `exch_orders`: `0`
