# Crypto Signal Outcome Tracking Report

**Generated UTC:** `2026-12-23T05:27:00Z`  
**Source Database:** `E:\AI tool for tr\data\sqlite\trading_system.db` (`cf_signals`, `cf_signal_transitions`, `cf_scan_cycles`)  
**Module:** `backend/app/crypto_futures/signal_store.py` (`evaluate_open_signals`)

## 1. Causal Resolution Rules Enforced

- **Closed candles only** (`b.is_closed == True`), opened strictly **after** `sig.candle_timestamp_utc`.
- **Entry bar reference:** `entry_bar_open_dt = sig_candle_dt + tf_sec` (persisted as `entry_candle_timestamp_utc`).
- **Conservative tie-breaking:** On any single bar touching both SL and TP, **SL wins**.
- **Partial TP1 + remaining 50%:** If TP1 triggers first and SL later hits, `realized_r = 0.5 * R:R_tp1 - 0.5`. Net `|net_r| <= 0.05` → **`BREAKEVEN`**; `> 0.05` → **`WIN_TP1`**; else **`LOSS_SL`**.
- **Fixed `holding_minutes`:** Measured as `bar_close_dt - entry_bar_open_dt` (minimum `1.0m`), eliminating prior `0.0m` clock-skew clamping.
- **Mode separation:** `SHADOW` signals are never labeled as executed trades; `BACKTEST`, `SHADOW`, `PAPER`, and `DEMO` are separated by `source_mode`.
- **Deduplication:** Unique `dedup_key = sha256(sym|provider|tf|strategy|candle_bucket)`.
- **Loss Reflexion hook:** Every newly resolved `LOSS_SL` triggers `ReflexionLossStore.record_loss_critique()` (SQLite FTS5).

## 2. All 11 Actionable `SHADOW` Signals Tracked (`8` Resolved, `3` Active)

| Signal ID | Symbol / TF | Dir / Strategy | Entry / SL / TP1 / TP2 | State / Outcome | Gross R | Cost (bps / R) | Net R | Hold (m) | Resolution Source | Closed UTC |
|---|---|---|---|---|---:|---|---:|---:|---|---|
| `cfs-7ea5bb60ab` | `ZECUSDT M15` | `LONG / VOL_EXPANSION` | `658.1 / 643.89 / 683.68 / 700.73` | `TP2_HIT / WIN_TP2` | `+2.4` | `12.5 / 0.0579` | **`+2.3421`** | `0.0`* | *(legacy pre-upgrade)* | `2026-12-22T20:00:00Z` |
| `cfs-71b3938d8e` | `DOGEUSDT M15` | `LONG / MOMENTUM` | `0.04839 / 0.04795 / 0.04901 / 0.04946` | `TP2_HIT / WIN_TP2` | `+1.9` | `12.0 / 0.1306` | **`+1.7694`** | `2.8`* | *(legacy pre-upgrade)* | `2026-12-22T20:15:00Z` |
| `cfs-9dc3f49ec4` | `DOGEUSDT M15` | `LONG / MOMENTUM` | `0.04838 / 0.04794 / 0.048998 / 0.04944` | `TP2_HIT / WIN_TP2` | `+1.9` | `12.0 / 0.1315` | **`+1.7685`** | `0.0`* | *(legacy pre-upgrade)* | `2026-12-22T20:15:00Z` |
| `cfs-7255c0d721` | `ZECUSDT M15` | `LONG / VOL_EXPANSION` | `700.99 / 682.55 / 734.17 / 756.30` | `SL_HIT / LOSS_SL` | `-1.0` | `12.5 / 0.0475` | **`-1.0475`** | `0.0`* | *(legacy pre-upgrade)* | `2026-12-22T20:15:00Z` |
| `cfs-0dfb7ae52d` | `ZECUSDT M15` | `LONG / VOL_EXPANSION` | `706.86 / 684.85 / 746.47 / 772.88` | `TP2_HIT / WIN_TP2` | `+2.4` | `12.5 / 0.0402` | **`+2.3598`** | **`75.0`** | `BINANCE_FUTURES_CLOSED_CANDLE` | `2026-12-22T21:45:00Z` |
| `cfs-2538f3f689` | `DOGEUSDT M15` | `LONG / VOL_EXPANSION` | `0.04968 / 0.04915 / 0.05064 / 0.05128` | `TP2_HIT / WIN_TP2` | `+2.4` | `12.0 / 0.1116` | **`+2.2884`** | **`60.0`** | `BINANCE_FUTURES_CLOSED_CANDLE` | `2026-12-22T21:30:00Z` |
| `cfs-ef2994d15a` | `SKYAIUSDT M15` | `LONG / MTF_CONFLUENCE` | `0.13338 / 0.12310 / 0.14982 / 0.16216` | `SL_HIT / LOSS_SL` | `-1.0` | `12.995 / 0.0169` | **`-1.0169`** | **`180.0`** | `BINANCE_FUTURES_CLOSED_CANDLE` | `2026-12-22T23:30:00Z` |
| `cfs-91bfddea3d` | `BTWUSDT M15` | `SHORT / MTF_CONFLUENCE` | `1.1009 / 1.19125 / 0.95633 / 0.84791` | `SL_HIT / LOSS_SL` | `-1.0` | `19.1 / 0.0233` | **`-1.0233`** | **`30.0`** | `BINANCE_FUTURES_CLOSED_CANDLE` | `2026-12-22T21:00:00Z` |
| `cfs-c8603b0ce6` | `BTWUSDT M15` | `LONG / MOMENTUM` | `1.1115 / 1.01745 / 1.24317 / 1.33722` | `ACTIVE / UNRESOLVED` | `—` | `12.0 / 0.0142` | `—` | `—` | pending | `—` |
| `cfs-9ccef3c195` | `BTWUSDT M15` | `SHORT / MTF_CONFLUENCE` | `1.1115 / 1.20555 / 0.96102 / 0.84816` | `ACTIVE / UNRESOLVED` | `—` | `28.561 / 0.0338` | `—` | `—` | pending | `—` |
| `cfs-c4aeea9463` | `SKYAIUSDT M15` | `SHORT / MOMENTUM` | `0.12082 / 0.12915 / 0.10915 / 0.10082` | `ACTIVE / UNRESOLVED` | `—` | `12.0 / 0.0174` | `—` | `—` | pending | `—` |

*\*Pre-upgrade Dec 22 rows intentionally preserved unmutated.*

## 3. Live Scan Cycle Continuity (`11` Total Cycles, Latest 5 Verified)

- `cf-45a304bf64` (`2026-12-23T05:16:00Z → 05:18:21Z`): `10/0` OK, `13` new, `0` resolved
- `cf-b486205e73` (`2026-12-23T05:09:26Z → 05:12:11Z`): `10/0` OK, `12` new, **`76` resolved** (`72` expired WAIT + `4` live outcomes!)
- `cf-2d75b53b91` (`2026-12-22T20:34:54Z → 20:37:05Z`): `10/0` OK, `12` new, `0` resolved
- `cf-053c137680` (`2026-12-22T20:28:38Z → 20:30:53Z`): `10/0` OK, `9` new, `3` resolved
- `cf-c91259f0d9` (`2026-12-22T20:22:57Z → 20:25:03Z`): `10/0` OK, `1` new, `0` resolved

## 4. Final Verdict

- **IMPLEMENTED:** Causal next-bar tracker, `BREAKEVEN` & partial TP1 accounting, fixed `holding_minutes`, `resolution_source`/`exit_price`/`market_data_reference`, FTS5 loss reflexion hook (`3` rows auto-stored).
- **VERIFIED:** `8` real resolved shadow signals (`5` `WIN_TP2`, `3` `LOSS_SL`), `72` expired `WAIT` signals isolated from win/loss stats, `test_causal_holding_minutes_and_partial_tp_be` & `test_signal_lifecycle_transitions_dedup_and_sl_tie_rule` (`28` passed).
- **PARTIALLY VERIFIED:** Live `BREAKEVEN`, `WIN_TP1`, `INVALIDATED`, and `CANCELLED` have `0` live occurrences so far (`BREAKEVEN` & partial TP1 verified via `TEST_FIXTURE`).
- **FAILED:** None in tracker execution; conflicting active signals on `BTWUSDT` (`LONG` + `SHORT`) flagged for reconciliation policy.
- **NOT TESTED:** Real broker-filled `DEMO` outcome reconciliation (awaiting Demo keys).
- **NOT READY FOR DEMO / LIVE:** `8` resolved shadow signals remain far below the `30–60+` evidence threshold.
