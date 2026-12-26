# Active Frozen SHADOW Challenger Campaigns (`C01`–`C06`)

**Generated UTC:** `2026-12-26T06:27:48.097419+00:00`  
**Worker PID:** `15056` (`shadow_live_worker_v1`)  
**Latest Heartbeat:** `[3, 'shadow_live_worker_v1', 15056, 3, 'ALIVE_READ_ONLY', '2026-12-26T06:27:53.241475+00:00']`  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Manual Signal Status:** **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`**

## Saved Model Artifacts (`data/models/shadow_v1/`)

| Campaign | Artifact Path | SHA-256 (16) |
| --- | --- | --- |
| `C01` | `E:\AI tool for tr\data\models\shadow_v1\catboost_eth_h1.cbm` | `a822376a8d88c9b5` |
| `C02` | `E:\AI tool for tr\data\models\shadow_v1\lgbm_eth_h1.joblib` | `6890a16b75dc9971` |
| `C05` | `E:\AI tool for tr\data\models\shadow_v1\xgb_eth_h1.joblib` | `bd9fdeefb6573342` |
| `C06` | `E:\AI tool for tr\data\models\shadow_v1\logreg_eth_h1.joblib` | `dfbaa3ca6fc4fcb9` |

## Cycle 1 Genuine Live Inference (Closed Binance USD-M Candles)

| Campaign | Live Output |
| --- | --- |
| `C01` | `{"raw_prob": 0.55394, "research_dir": "LONG_CANDIDATE", "manual_signal": "WAIT"}` |
| `C02` | `{"raw_prob": 0.5784, "research_dir": "LONG_CANDIDATE", "manual_signal": "WAIT"}` |
| `C05` | `{"raw_prob": 0.56174, "research_dir": "LONG_CANDIDATE", "manual_signal": "WAIT"}` |
| `C06` | `{"raw_prob": 0.51822, "research_dir": "NEUTRAL", "manual_signal": "WAIT"}` |
| `C03` | `{"sma20": 1476.17, "sma50": 1663.81, "research_dir": "SHORT_CANDIDATE", "manual_signal": "WAIT"}` |
| `C04` | `{"sma20": 46885.54, "sma50": 56645.17, "research_dir": "SHORT_CANDIDATE", "manual_signal": "WAIT"}` |

All 6 campaigns remain **`ACTIVE_EXPLORATORY_SHADOW`** with `final_manual_signal='WAIT'`.
