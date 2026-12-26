# Phase 57 — Volume Profile

**Generated UTC:** `2026-12-26T05:17:12.083824+00:00`  
**Acceptance ID:** `p57acc-f44c64456c4c`  
**SQLite `PRAGMA quick_check`:** `ok` (`p43_settlement_ledger=190`, `p35_immutable_predictions=5`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.8`, `execution_allowed=False`  
**Overall Verdict:** **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** (`passed=21`, `failed=11`)

Rolling causal VWAP deviation ablation tested (`D_rolling_vwap_dev_proxy`, OOS AUC `0.5148`, net `-60.3 bps` at 10 bps cost — labeled `OHLCV_PROXY_ONLY_NOT_L2_ORDERBOOK`).
