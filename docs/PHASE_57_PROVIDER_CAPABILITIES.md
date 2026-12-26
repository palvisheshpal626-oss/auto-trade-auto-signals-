# Phase 57 — Provider Capabilities & Live Venue Reachability

**Generated UTC:** `2026-12-26T05:17:12.083824+00:00`  
**Acceptance ID:** `p57acc-f44c64456c4c`  
**SQLite `PRAGMA quick_check`:** `ok` (`p43_settlement_ledger=190`, `p35_immutable_predictions=5`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.8`, `execution_allowed=False`  
**Overall Verdict:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** (`passed=21`, `failed=11`)

| Venue | Live Snapshot Status | BTC Mid / Cycles | Error |
| --- | --- | ---: | --- |
| `binance_usdm` | `OK` | 3 |  |
| `bybit_linear` | `OK` | 48932.25 |  |
| `okx_swap` | `UNAVAILABLE` | N/A | timed out |
| `bitget_usdt_futures` | `OK` | 48935.15 |  |
| `gate_usdt_futures` | `OK` | 48938.65 |  |
| `kraken_futures` | `OK` | 48924.5 |  |
| `coinbase_spot` | `OK` | 48926.395 |  |

Liquidation coverage limitation disclosed in `PROVIDER_CAPABILITIES`: public feeds (`forceOrder`, `allLiquidation`, `liquidation-orders`) are throttled or non-exhaustive.
