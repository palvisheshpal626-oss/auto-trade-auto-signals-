# Crypto Signal Performance Audit

**Generated UTC:** `2026-12-23T05:27:00Z`  
**Source Database:** `E:\AI tool for tr\data\sqlite\trading_system.db` (backed up before changes to `E:\AI tool for tr\data\backups\pre_cf_perf_fincept_20261223_103110\`)  
**Method:** Direct SQLite inspection, `GET /api/v1/crypto-futures/performance?source_mode=SHADOW`, unit tests (`pytest`: `28 passed, 0 failed`), and browser UI verification (`http://127.0.0.1:3000/crypto-futures`).

## 1. Baseline Reconciliation (Dec 22 Reports → Live Dec 23 Database)

| Metric | Dec 22 Initial Report | Dec 22 Late Snapshot | Dec 23 Start (Phase 0) | Dec 23 Final Snapshot |
|---|---:|---:|---:|---:|
| `cf_scan_cycles` | `7` | `8` | `9` | **`11`** |
| `cf_signals` | `59` | `68` | `80` | **`106`** (API snapshot at `105`) |
| `cf_signal_transitions` | `183` | `217` | `255` | **`415`** |
| `cf_strategy_validations` | `50` | `50` | `50` | **`50`** (`16` updated to `4,500` bars) |
| `cf_loss_reflexions` (new FTS5) | — | — | `0` | **`3`** |
| `mt5_synced_deals` (safety) | `27` | `27` | `27` | **`27`** (unchanged) |
| `m19_trades` (safety) | `16` | `16` | `16` | **`16`** (unchanged) |
| `exch_orders` (safety) | `0` | `0` | `0` | **`0`** (unchanged) |

*All historical signals and losses were preserved intact. Zero records were deleted, reset, or fabricated.*

## 2. Code & Schema Defects Found in Phase 1 Audit

1. **Synthetic `profit_factor = 99.0` sentinel (`signal_store.py:837` & `backtester.py:132`):** Replaced with `profit_factor = None` and explicit `profit_factor_status = "UNDEFINED — NO LOSSES OBSERVED"` (or `"NO_RESOLVED_TRADES"`).
2. **`holding_minutes` clock-skew bug (`signal_store.py:769`):** Subtracting `generation_timestamp_utc` from the resolved candle's open timestamp clamped values to `0.0` (seen on `cfs-7ea5bb60ab`, `cfs-9dc3f49ec4`, `cfs-7255c0d721`). Fixed to use `bar_close_dt - entry_bar_open_dt` (subsequent resolutions recorded realistic `30.0m`, `60.0m`, `75.0m`, `180.0m`).
3. **Missing signal-level provenance & calibration fields (`models.py`):** Added `source_mode`, `entry_candle_timestamp_utc`, `exit_price`, `partial_tp1_exit_price`, `resolution_source`, `resolution_candle_timestamp_utc`, `market_data_reference`, `historical_strategy_win_rate_pct`, `resolved_sample_size`, `win_rate_ci_95_low/high`, `probability_model_version`, `calibration_sample_size`. Earlier pre-upgrade resolved rows remain unmutated with `resolution_source = null` and `hold = 0.0/2.8m`.
4. **Missing `BREAKEVEN` outcome & separation of modes:** Added `BREAKEVEN` classification (`|net_r| <= 0.05` after partial TP1 close) and `source_mode` filtering (`BACKTEST`, `SHADOW`, `PAPER`, `DEMO`).
5. **Single-tail OOS validation loophole (`backtester.py`):** Caught live when `ETHUSDT CF_MOMENTUM` (`wf=-0.1176R`, `DD=10.485R`) and `ETHUSDT CF_BREAKOUT_RETEST` (`wf=-0.0293R`, `2.0x=-0.0368R`) passed `VALIDATED_OOS`. Tightened gate to require `wf_exp > 0`, `s15_exp > 0`, and `oos_dd <= 10.0R`; reclassified both rows to `FRAGILE_STRESS`.
6. **Multi-strategy conflict observation:** On `BTWUSDT M15`, two contradicting `ACTIVE` shadow signals exist simultaneously (`cfs-c8603b0ce6 LONG CF_MOMENTUM` and `cfs-9ccef3c195 SHORT CF_MTF_CONFLUENCE`). Documented as a blocker requiring conflict reconciliation before Demo/Live execution.
7. **UI display cap observation:** `frontend/src/app/crypto-futures/page.tsx` fetches `signals?limit=100`, so the oldest resolved row (`cfs-7ea5bb60ab`) dropped off the Tab 4 table once total signals reached `105` (backend KPIs still count all `105` rows accurately).

## 3. Exact Live Signal Inventory (`cf_phase2_live_api.json`, `n = 105` SHADOW Signals)

- **Total generated:** `105` (`LONG = 8`, `SHORT = 3`, `WAIT = 94`, `actionable = 11`, `validated = 11`, `rejected = 0`)
- **Unresolved:** `25` (`3` `ACTIVE` actionable + `22` `WAITING_FOR_CONFIRMATION`)
- **Expired (`WAIT` TTL):** `72` (excluded from win rate, PF, and expectancy)
- **Invalidated / Cancelled:** `0` / `0`
- **Resolved trades (`wins + losses + breakeven`):** **`8`** (`wins = 5`, `losses = 3`, `breakeven = 0`)
- **Win rate (`5 / (5 + 3) × 100`):** **`62.50%`** | Wilson 95% CI: **`30.57% – 86.32%`**
- **Profitable per 10 resolved (scaled):** **`6.25`** (`full_10_sample_available = False`)
- **Gross Profit / Loss (Net R):** `+10.5282R` / `3.0877R` | **Gross PnL:** `+8.0000R` | **Net PnL:** **`+7.4405R`**
- **Profit Factor:** **`3.41`** (`DEFINED`) | **Expectancy:** **`+0.9301R`** | **Avg Win / Loss:** `+2.1056R` / `-1.0292R`
- **Max Drawdown:** **`2.0708R`** | **Avg Holding Time:** `43.5 min` | **Est. Costs Sum:** `158.16 bps` (`fees=110.0`, `slippage=22.0`, `funding=5.61`; note negative funding credits are excluded conservatively from `estimated_total_cost_bps` floor)

## 4. Final Verdict

- **IMPLEMENTED:** Full schema/analytics audit fixes, `BREAKEVEN`, zero-sentinel PF, Wilson 95% CI, `holding_minutes` fix, mode separation, tightened WF gate.
- **VERIFIED:** Exact SQLite reconciliation (`105/106` signals, `8` resolved = `5W/3L/0BE`, `PF=3.41`), `pytest` (`28` passed across 5 suites), browser Tab 4 & Tab 5 (`0` console/HTTP `>= 400` errors).
- **PARTIALLY VERIFIED:** `resolution_source` and realistic `holding_minutes` verified on the `4` post-upgrade resolutions (`30–180m`); `4` earlier Dec 22 resolutions retain legacy `hold=0.0/2.8m` and `src=null`. Tab 4 Outcome History caps at `limit=100` fetched rows.
- **FAILED:** Multi-strategy conflict reconciliation (`BTWUSDT` simultaneous LONG & SHORT ACTIVE) not yet enforced; `0/50` strategy runs pass tightened `VALIDATED_OOS`.
- **NOT TESTED:** Live `DEMO`, `PAPER`, or `BACKTEST` rows in `cf_signals` (`SHADOW` only).
- **NOT READY FOR DEMO:** Adapter is `DATA_ONLY` and `0/50` strategies pass tightened `VALIDATED_OOS`.
- **NOT READY FOR LIVE:** `NOT_READY_FOR_LIVE`.
