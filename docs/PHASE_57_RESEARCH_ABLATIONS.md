# Phase 57 — Causal Research Ablations (OHLCV Proxies)

**Generated UTC:** `2026-12-26T05:17:12.083824+00:00`  
**Acceptance ID:** `p57acc-f44c64456c4c`  
**SQLite `PRAGMA quick_check`:** `ok` (`p43_settlement_ledger=190`, `p35_immutable_predictions=5`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.8`, `execution_allowed=False`  
**Overall Verdict:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** (`passed=21`, `failed=11`)

| Experiment | Train N | OOS N | OOS AUC | Top-20% Gross bps | Top-20% Net bps (10bps cost) | Data Note |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `A_price_ret1_only` | 10500 | 4500 | 0.5078 | -35.97 | -45.97 | `OHLCV_PROXY_ONLY_NOT_L2_ORDERBOOK` |
| `B_ohlcv_body_pressure_proxy` | 10500 | 4500 | 0.508 | -21.44 | -31.44 | `OHLCV_PROXY_ONLY_NOT_L2_ORDERBOOK` |
| `C_ohlcv_clv_and_vol_ratio_proxy` | 10500 | 4500 | 0.5089 | -6.94 | -16.94 | `OHLCV_PROXY_ONLY_NOT_L2_ORDERBOOK` |
| `D_rolling_vwap_dev_proxy` | 10500 | 4500 | 0.5148 | -50.3 | -60.3 | `OHLCV_PROXY_ONLY_NOT_L2_ORDERBOOK` |
| `E_combined_causal_ohlcv_proxies` | 10500 | 4500 | 0.5096 | -32.73 | -42.73 | `OHLCV_PROXY_ONLY_NOT_L2_ORDERBOOK` |

**Scientific finding:** Causal OHLCV proxies do **not** achieve positive net expectancy after 10 bps round-trip costs. True historical L2 order-book capture is required before claiming microstructure alpha.
