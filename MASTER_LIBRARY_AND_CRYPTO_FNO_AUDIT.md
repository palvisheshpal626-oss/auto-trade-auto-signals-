# MASTER LIBRARY FUNCTIONAL AUDIT & CRYPTO F&O COVERAGE REPORT

**Date (UTC):** `2026-12-27T04:14:00+00:00`
**Branch:** `fix/cf-signal-clarity-and-performance`
**HEAD before report:** `020da69`
**Windows Resources (Live):** `RAM 3.77 / 15.23 GB free` | `Commit 11.09 GB free` | `Pagefile 15,872 MB` | `C: 89.28 GB free` | `E: 33.30 GB free`

## 1. Functional Library Verification Table (22 Audited Across 6 Envs)

| Library | Env | Status | Exact Tool Output |
| --- | --- | --- | --- |
| `ccxt` | `prod_py313` | `OK` (`L3/L4`) | `4.5.99` (`106` exchanges) |
| `polars` | `prod_py313` | `OK` (`L3`) | `2.2.0` (`pct_change().mean() = 0.0198`) |
| `numba` | `prod_py313` | `OK` (`L3`) | `0.68.1` (`@njit` sum = `12.0`) |
| `duckdb` | `prod_py313` | `OK` (`L5/L6`) | `2.0.1` (**`687,797` `cf_candles` rows**) |
| `talib` | `prod_py313` | `OK` (`L3/L5`) | `0.8.4` (`RSI(14) = 100.0`) |
| `qlib` | `py311_qlib` | `OK` (`L2/L4`) | `0.9.7` |
| `lightgbm` | `py311_qlib` | `OK` (`L3/L4`) | `4.7.0` (`score = 0.525`) |
| `catboost` | `fincept` | `OK` (`L3/L4`) | `1.2.10` (`score = 1.0`) |
| `xgboost` | `prod_py313` | `OK` (`L3/L4`) | `3.4.1` (`score = 1.0`) |
| `optuna` | `prod_py313` | `OK` (`L3`) | `5.1.0` (`best_value = 0.0373`) |
| `river` | `prod_py313` | `OK` (`L3`) | `0.27.0` (`predict_proba_one = 0.501`) |
| `nautilus_trader` | `py311_exec` | `OK` (`L2/L4`) | `1.221.0` |
| `hftbacktest` | `py311_hft` | `OK` (`L2/L4`) | `2.4.4` |
| `mlflow` | `py311_qlib` | `OK` (`L2`) | `3.19.0` |
| `pypfopt` | `fincept` | `OK` (`L2`) | `1.6.0` |
| `ruptures` | `fincept` | `OK` (`L2`) | `v1.1.10` |
| `sklearn` | `prod_py313` | `OK` (`L3/L5`) | `1.10.0` |
| `vectorbt` | `py311_quant` | `COLD_IMPORT_TIMEOUT_20S` | Installed earlier (`1.2.3`); exceeded 20s probe timeout |
| `pysr` | `py311_quant` | `COLD_IMPORT_TIMEOUT_20S` | Installed earlier (`2.7.3` + Julia `1.13.5`); exceeded 20s probe timeout |
| `cryptofeed` | `prod_py313` | `BLOCKED_EXTERNAL_DEPENDENCY` | `order-book==0.6.1` requires MSVC 14.0+ Build Tools (`cryptofeed` has no `__version__`) |
| `freqtrade` | `prod_py313` | `L0_NOT_INSTALLED` | `ModuleNotFoundError: No module named 'freqtrade'` |
| `rdagent` | `prod_py313` | `BLOCKED_EXTERNAL_DEPENDENCY` | Not installed; no local Ollama / LLM API credentials |

## 2. Verified Multi-Exchange Crypto Universe (`cf_multi_exchange_instruments`)

- **Total venue instruments:** **`7,183`**
- **Unique base cryptocurrencies:** **`1,950`**
- **Pure Crypto F&O (`PERPETUAL` / `LINEARPERPETUAL` / `LINEARFUTURES` / `INVERSE` / `QUARTER`):** **`5,521`**
- **Binance `SPOT`:** **`1,389`**
- **Binance `TRADIFI_PERPETUAL` (equity/commodity/tradfi):** **`273`**

| Exchange | Market Type | Count |
| --- | --- | --- |
| `BINANCE` | `SPOT` | `1,389` |
| `MEXC` | `PERPETUAL` | `1,153` |
| `GATEIO` | `PERPETUAL` | `1,029` |
| `BITGET` | `PERPETUAL` | `927` |
| `BYBIT` | `LINEARPERPETUAL` | `903` |
| `KUCOIN` | `PERPETUAL` | `722` |
| `BINANCE` | `PERPETUAL` | `561` |
| `BINANCE` | `TRADIFI_PERPETUAL` | `273` |
| `HYPERLIQUID` | `PERPETUAL` | `177` |
| `BYBIT` | `LINEARFUTURES` | `40` |
| `KUCOIN` | `INVERSE` | `5` |
| `BINANCE` | `CURRENT_QUARTER` | `2` |
| `BINANCE` | `NEXT_QUARTER` | `2` |

## 3. Immutable Safety Locks
`shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false` | **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`**
