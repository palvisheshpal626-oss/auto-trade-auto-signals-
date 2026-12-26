# Phase 56 — Bounded Strategy Evolution (4 Generations × 6 Genomes)

**Generated UTC:** `2026-12-26T05:25:50.138475+00:00`  
**Acceptance ID:** `p56acc-2097c97ee60d`  
**Controller Checkpoint:** `p56-campaign-done`  
**SQLite `PRAGMA quick_check`:** `ok` (`p43_settlement_ledger=190`, `p35_immutable_predictions=5`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.8`, `execution_allowed=False`  
**Overall Verdict:** **`NO_APPROVED_CHAMPION`** | **`NO_VALIDATED_ECONOMIC_EDGE`** | **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`** (`passed=23`, `failed=9`)

Best genome selected strictly on DEV split: **`gen1-cand4`** (`threshold_z24=-1.76`, `dev_net_bps=-16.07`, `oos_net_bps=-13.69`, `oos_win_rate=0.5465`, status=`REJECTED`).

| Strategy ID | Gen | Parent | z24 Thr | Dev N | Dev Net bps | OOS N | OOS Net bps | OOS WR | Status |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `gen0-cand0` | 0 | `gen0-meanrev-long` | -0.95 | 2700 | -18.15 | 1214 | -38.01 | 0.4901 | `REJECTED` |
| `gen0-cand1` | 0 | `gen0-meanrev-long` | -1.62 | 1193 | -20.86 | 529 | -17.02 | 0.5406 | `REJECTED` |
| `gen0-cand2` | 0 | `gen0-meanrev-long` | -0.78 | 3198 | -17.79 | 1429 | -42.57 | 0.4829 | `REJECTED` |
| `gen0-cand3` | 0 | `gen0-meanrev-long` | -1.11 | 2297 | -20.66 | 1014 | -29.3 | 0.4921 | `REJECTED` |
| `gen0-cand4` | 0 | `gen0-meanrev-long` | -2.31 | 353 | -31.07 | 177 | -47.29 | 0.5198 | `REJECTED` |
| `gen0-cand5` | 0 | `gen0-meanrev-long` | -0.55 | 3799 | -17.09 | 1685 | -43.39 | 0.4813 | `REJECTED` |
| `gen1-cand0` | 1 | `gen0-cand5` | -0.98 | 2622 | -18.06 | 1169 | -36.67 | 0.4902 | `REJECTED` |
| `gen1-cand1` | 1 | `gen0-cand5` | -0.93 | 2750 | -17.57 | 1240 | -38.33 | 0.4903 | `REJECTED` |
| `gen1-cand2` | 1 | `gen0-cand5` | -2.24 | 402 | -24.68 | 201 | -32.06 | 0.5473 | `REJECTED` |
| `gen1-cand3` | 1 | `gen0-cand5` | -1.6 | 1234 | -21.01 | 544 | -16.57 | 0.5349 | `REJECTED` |
| `gen1-cand4` | 1 | `gen0-cand5` | -1.76 | 952 | -16.07 | 419 | -13.69 | 0.5465 | `REJECTED` |
| `gen1-cand5` | 1 | `gen0-cand5` | -0.65 | 3553 | -17.53 | 1576 | -43.58 | 0.4841 | `REJECTED` |
| `gen2-cand0` | 2 | `gen1-cand4` | -1.21 | 2039 | -22.06 | 902 | -27.0 | 0.5022 | `REJECTED` |
| `gen2-cand1` | 2 | `gen1-cand4` | -0.85 | 2987 | -16.53 | 1346 | -41.96 | 0.4837 | `REJECTED` |
| `gen2-cand2` | 2 | `gen1-cand4` | -1.61 | 1219 | -21.07 | 538 | -17.24 | 0.5372 | `REJECTED` |
| `gen2-cand3` | 2 | `gen1-cand4` | -2.05 | 593 | -20.91 | 270 | -30.37 | 0.5519 | `REJECTED` |
| `gen2-cand4` | 2 | `gen1-cand4` | -1.39 | 1621 | -23.2 | 723 | -19.51 | 0.5118 | `REJECTED` |
| `gen2-cand5` | 2 | `gen1-cand4` | -2.37 | 310 | -33.13 | 164 | -58.73 | 0.5122 | `REJECTED` |
| `gen3-cand0` | 3 | `gen2-cand1` | -0.84 | 3016 | -16.72 | 1352 | -41.61 | 0.4837 | `REJECTED` |
| `gen3-cand1` | 3 | `gen2-cand1` | -1.24 | 1962 | -22.98 | 876 | -24.78 | 0.5034 | `REJECTED` |
| `gen3-cand2` | 3 | `gen2-cand1` | -0.98 | 2622 | -18.06 | 1169 | -36.67 | 0.4902 | `REJECTED` |
| `gen3-cand3` | 3 | `gen2-cand1` | -1.79 | 907 | -18.08 | 399 | -14.71 | 0.5464 | `REJECTED` |
| `gen3-cand4` | 3 | `gen2-cand1` | -0.56 | 3778 | -17.35 | 1675 | -43.05 | 0.4818 | `REJECTED` |
| `gen3-cand5` | 3 | `gen2-cand1` | -0.71 | 3394 | -18.47 | 1503 | -44.94 | 0.4797 | `REJECTED` |
