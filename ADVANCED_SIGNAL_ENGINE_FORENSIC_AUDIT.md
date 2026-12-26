# Advanced Signal Engine Forensic Audit

**Project:** `E:\AI tool for tr` | **Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `5f8399a`
**Database Snapshot:** `data/sqlite/trading_system.db` (`2026-12-26T15:29Z`)

## 1. Exact Root Cause of Every Reported Dashboard Anomaly

| Observed Condition | Exact Root Cause (File / Line / DB Evidence) |
| :--- | :--- |
| **Discovered: `517`, Scanned: `250`, Stale: `241`** | `backend/app/crypto_futures/engine.py:57` sets `ws_max_symbols=12` (only 12 symbols live on WS). `engine.py:123` runs `run_scan_cycle(max_symbols=10, ...)`. Measured cycle `cf-bdb7eab838` took **`48,005 ms`** (`48.0 s`) for just `10` symbols → full `517`-symbol sweep takes **~41 minutes**, causing `241` symbols to age past freshness. `cf_universe_screen=517`, `cf_symbol_analyses=464`. |
| **Repeated `1.60` R:R vs `min_reward_risk=1.80`** | `backend/app/crypto_futures/strategies.py:587` (`CF_MTF_CONFLUENCE`, which generates **`1,311 / 2,426` = `54.0%`** of all `cf_signals`!) hardcodes `default_params = {"sl_atr": 1.6, "tp1_r": 1.6, "tp2_r": 2.8}`. Also `strategies.py:224` (`tp1_r: 1.4`) and `strategies.py:406` (`tp1_r: 1.6`). That mathematically guarantees failure against `min_reward_risk=1.80`. |
| **`Strategy validation: NOT_TESTED`** | Honest gate state on live `cf_signals` rows (no strategy has passed independent prospective certification). |
| **`Expected net value: UNAVAILABLE`** | Live `cf_signals` rows carry `estimated_total_cost_r: null`, `expected_gross_value_r: null`, `expected_net_value_r: null` because validated economic probability distributions are unavailable. |
| **`CALIBRATED (310/30)` display** | Legacy `cf-platt-cal-v1.0.0` sets `calibration_status: "CALIBRATED"` once `calibration_sample_size >= 30` (`310` observed rows). **Strict 3-way purged validation (`eval_n=3,714`) proves `BSS < 0` (`-0.00793` to `-0.04254`)**, so true calibrated probability status is **`CALIBRATED_PROBABILITY_UNAVAILABLE`**. |
| **`AUTO: STOPPED` while scanner `RUNNING`** | Two separate services: `AUTO:` in `TerminalShell.tsx` reads MT5 `FundManager` (intentionally `STOPPED`), while `AITradingTerminal_ShadowSupervisor` + `cf_scan_cycles` are **`RUNNING`**. **Fixed:** label updated to **`MT5 AUTO:`** with tooltip explaining separation. |
| **Expired signals (`2,043 / 2,426` = `84.2%`)** | Majority of `cf_signals` (`WAIT=1,821`, `LONG=443`, `SHORT=162`) age out without triggering entry. Realized outcomes: `WIN_TP2=85`, `WIN_TP1=42`, `BREAKEVEN=4`, `LOSS_SL=183` → **`127 / 314` (`40.45%` raw TP win rate)**. |

## 2. Full `cf_signals` SQLite Reconciliation (`n=2,426`)

- **By direction:** `WAIT`: `1,821` | `LONG`: `443` | `SHORT`: `162`
- **By lifecycle:** `EXPIRED`: `2,043` | `SL_HIT`: `210` | `TP2_HIT`: `85` | `WAITING_FOR_CONFIRMATION`: `42` | `REJECTED`: `37` | `ACTIVE`: `9`
- **By outcome:** `EXPIRED`: `2,024` | `LOSS_SL`: `183` | `UNRESOLVED`: `88` | `WIN_TP2`: `85` | `WIN_TP1`: `42` | `BREAKEVEN`: `4`
- **By strategy:** `CF_MTF_CONFLUENCE`: `1,311` | `CF_TREND_FOLLOWING`: `453` | `CF_PULLBACK_CONTINUATION`: `197` | `CF_MOMENTUM`: `171` | `CF_ORDERFLOW_CONFIRMATION`: `85` | `CF_RANGE_TRADING`: `71` | `CF_BREAKOUT_RETEST`: `61` | `CF_FUNDING_BASIS_MEAN_REV`: `41` | `CF_VOL_EXPANSION`: `24` | `CF_MEAN_REVERSION`: `12`
- **Supporting tables:** `cf_scan_cycles=207`, `cf_signal_transitions=10,318`, `cf_loss_reflexions=183`, `cf_strategy_validations=100`, `cf_feature_ablations=60`, `cf_factor_registry=10`.
