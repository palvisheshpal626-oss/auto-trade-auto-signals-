# CatBoost vs LightGBM vs XGBoost vs LogReg Economic Benchmark (`H1`, 24h Horizon)

**Generated UTC:** `2026-12-26T06:22:07.690882+00:00`  
**Recovery Commit Baseline:** `f2f91c7` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Overall Acceptance Status:** **`MANUAL_SIGNAL_NOT_READY`** (`NO_VALIDATED_CHAMPION` / `NO_VALIDATED_ECONOMIC_EDGE` / Live signal: **`WAIT`**)

| Symbol | Model | OOS AUC | OOS Brier | Base Brier | BSS | LogLoss | Top-20% N | Top-20% Net (10bps) | Time ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ETHUSDT` | `LogReg` | 0.5323 | 0.2493 | 0.24993 | 0.00253 | 0.6917 | 899 | 15.0 | 9.9 |
| `ETHUSDT` | `LightGBM` | 0.5508 | 0.24707 | 0.24993 | 0.01145 | 0.6868 | 899 | 40.29 | 47.2 |
| `ETHUSDT` | `XGBoost` | 0.548 | 0.24723 | 0.24993 | 0.01081 | 0.6873 | 901 | 33.69 | 2042.7 |
| `ETHUSDT` | `CatBoost` | 0.5526 | 0.24691 | 0.24993 | 0.01208 | 0.6868 | 899 | 41.88 | 306.1 |
| `BTCUSDT` | `LogReg` | 0.5473 | 0.24984 | 0.25015 | 0.00121 | 0.6928 | 899 | -30.15 | 8.7 |
| `BTCUSDT` | `LightGBM` | 0.5253 | 0.25378 | 0.25015 | -0.01454 | 0.7027 | 900 | -29.54 | 34.6 |
| `BTCUSDT` | `XGBoost` | 0.5227 | 0.25219 | 0.25015 | -0.00819 | 0.6984 | 899 | -29.16 | 36.9 |
| `BTCUSDT` | `CatBoost` | 0.5253 | 0.25022 | 0.25015 | -0.00031 | 0.6937 | 899 | -22.64 | 219.5 |

**Key Finding:** On **`ETHUSDT H1`**, **`CatBoost 1.2.10`** outperformed all other models (`AUC=0.5526`, `Brier=0.24691`, **`BSS=+0.01208`**, **`top20_net_10bps=+41.88 bps`**). On **`BTCUSDT H1`**, all 4 models produced negative top-20% net bps (`-22.64` to `-30.15 bps`).

### `ETHUSDT H1 LightGBM` Monotonic Coverage Table

| Selection Bucket | N | Gross bps | Net bps (10bps cost) |
| --- | ---: | ---: | ---: |
| Top 1% | 45 | 425.3 | 415.3 |
| Top 5% | 236 | 116.77 | 106.77 |
| Top 10% | 451 | 107.44 | 97.44 |
| Top 15% | 677 | 71.56 | 61.56 |
| Top 20% | 899 | 50.29 | 40.29 |
| Top 30% | 1353 | 32.89 | 22.89 |
| Top 100% | 4495 | -0.45 | -10.45 |
