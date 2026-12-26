# Phase 56 — AI Model Research Tournament

**Generated UTC:** `2026-12-26T05:25:50.138475+00:00`  
**Acceptance ID:** `p56acc-2097c97ee60d`  
**Controller Checkpoint:** `p56-campaign-done`  
**SQLite `PRAGMA quick_check`:** `ok` (`p43_settlement_ledger=190`, `p35_immutable_predictions=5`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.8`, `execution_allowed=False`  
**Overall Verdict:** **`NO_APPROVED_CHAMPION`** | **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (`passed=23`, `failed=9`)

Evaluated on identical 10-feature causal matrix (`BTCUSDT` H1, 70/30 chronological split, 10 bps round-trip cost):

| Model | OOS AUC | OOS Brier | Top-20% Gross bps | Top-20% Net bps (10bps) | Time ms | Qualified |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `LogisticRegression` | 0.5385 | 0.2495 | -17.12 | -27.12 | 45.9 | `False` |
| `RandomForest` | 0.5288 | 0.2549 | -9.55 | -19.55 | 1098.4 | `False` |
| `HistGradientBoosting` | 0.4934 | 0.2732 | -21.09 | -31.09 | 161.4 | `False` |
| `LightGBM` | 0.5098 | 0.2719 | -17.27 | -27.27 | 107.0 | `False` |
