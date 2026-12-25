# Crypto Futures Backtest and Forward Test Report

**Generated UTC:** `2026-12-22T20:35:00Z`  
**Evidence Snapshot:** `cf_final_evidence.json` (`50` persisted runs in `cf_strategy_validations`, `7` scan cycles, `1` resolved forward trade).  
**Module:** `backend/app/crypto_futures/backtester.py` (`run_strategy_validation`)

## 1. Anti-Leakage Methodology (§14)

- **Closed candles only** (`c.is_closed == True`).
- **Next-bar open entry:** Bar `i` evaluates strictly slices `[:i+1]`; valid signals enter at bar `i+1` open.
- **Conservative intrabar tie-breaking:** If both SL and TP touch within one bar, **SL wins**.
- **No overlapping positions** per single strategy-symbol pair (`i = exit_bar + 1`).
- **Chronological split with embargo (`embargo_bars = 8`):** Train `50%` / Validation `20%` / Out-of-Sample `30%`.
- **Purged Walk-Forward CV:** `3` contiguous OOS windows with `8`-bar embargo gaps.
- **Stress Matrix:** Base (`10 bps` RT fee / `4 bps` slippage / `1 bps` per 8h funding), 1.5x (`15 / 6 / 2`), 2.0x (`20 / 10 / 3`).
- **Parameter Sensitivity:** `±20%` around default `sl_atr`.
- **Monte Carlo Bootstrap:** `1,000` trade-order resamples (`seed = 42`) reporting `p05/p50/p95` final R and `prob_positive_pct`.
- **Labeling Disclosure:** Column `oos_max_dd_pct` stores max drawdown in **R-unit drawdown proxy** (not `%` equity), labeled explicitly in `backtester.py:280` and UI.

## 2. Historical Validation Summary (`50` Runs, H1 `1,000` Bars: `2026-11-11` → `2026-12-22`)

- **Total runs:** `50` (`10` strategies × `5` symbols: `BTCUSDT`, `ETHUSDT`, `BNBUSDT`, `SOLUSDT`, `XRPUSDT`)
- **`VALIDATED_OOS`:** **`0`**
- **`INSUFFICIENT_SAMPLE` (`oos_trades < 15`):** **`40`** (`31` had `1–13` OOS trades; `9` had `0` OOS trades)
- **`NOT_TESTED_NEEDS_DERIVATIVES`:** **`10`** (`CF_FUNDING_BASIS_MEAN_REV` × `5`, `CF_ORDERFLOW_CONFIRMATION` × `5`)

| Strategy | Symbol | TF | Train / Val / OOS | WR% | PF | Base Exp (R) | Max DD (R) | WF (n / Exp R) | 1.5x / 2.0x Stress (R) | SL `-20% / +20%` (R) | MC p05 / p50 / %Pos | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `CF_PULLBACK_CONTINUATION` | `BNBUSDT` | `H1` | `17 / 5 / 13` | `23.08` | `0.599` | `-0.3213` | `6.787` | `24 / -0.3973` | `-0.3920 / -0.4792` | `-0.2677 / -0.3788` | `-11.40 / -4.55 / 18.7%` | `INSUFFICIENT_SAMPLE` |
| `CF_PULLBACK_CONTINUATION` | `ETHUSDT` | `H1` | `15 / 9 / 13` | `30.77` | `0.805` | `-0.1480` | `3.382` | `30 / -0.4667` | `-0.2021 / -0.2685` | `-0.2225 / -0.1390` | `-10.65 / -2.03 / 35.0%` | `INSUFFICIENT_SAMPLE` |
| `CF_MOMENTUM` | `ETHUSDT` | `H1` | `14 / 6 / 12` | `41.67` | `1.485` | `+0.3144` | `5.633` | `24 / +0.3222` | `+0.2589 / +0.1900` | `-0.1264 / +0.0632` | `-6.45 / +3.78 / 81.4%` | `INSUFFICIENT_SAMPLE` |
| `CF_PULLBACK_CONTINUATION` | `XRPUSDT` | `H1` | `17 / 5 / 12` | `25.00` | `0.596` | `-0.3388` | `5.092` | `21 / +0.1029` | `-0.4036 / -0.4839` | `-0.3909 / +0.2514` | `-11.30 / -4.06 / 19.6%` | `INSUFFICIENT_SAMPLE` |
| `CF_MOMENTUM` | `SOLUSDT` | `H1` | `18 / 7 / 11` | `54.55` | `2.182` | `+0.5912` | `3.323` | `25 / +0.1358` | `+0.5383 / +0.4733` | `+0.4403 / +0.8168` | `-2.18 / +6.49 / 85.9%` | `INSUFFICIENT_SAMPLE` |
| `CF_MOMENTUM` | `XRPUSDT` | `H1` | `14 / 5 / 11` | `45.45` | `1.551` | `+0.3074` | `3.421` | `21 / +0.3449` | `+0.2408 / +0.1594` | `+0.2311 / -0.1120` | `-4.36 / +3.51 / 71.6%` | `INSUFFICIENT_SAMPLE` |
| `CF_MOMENTUM` | `BNBUSDT` | `H1` | `14 / 6 / 11` | `36.36` | `0.830` | `-0.1211` | `4.419` | `23 / -0.2438` | `-0.1932 / -0.2808` | `-0.0921 / +0.4982` | `-8.68 / -1.51 / 36.8%` | `INSUFFICIENT_SAMPLE` |
| `CF_MOMENTUM` | `BTCUSDT` | `H1` | `13 / 8 / 11` | `36.36` | `0.892` | `-0.0753` | `4.315` | `26 / -0.0466` | `-0.1357 / -0.2088` | `-0.3297 / +0.2716` | `-8.14 / -0.90 / 40.5%` | `INSUFFICIENT_SAMPLE` |
| `CF_PULLBACK_CONTINUATION` | `BTCUSDT` | `H1` | `16 / 6 / 11` | `18.18` | `0.548` | `-0.3736` | `6.812` | `25 / -0.2438` | `-0.4358 / -0.5130` | `-0.4605 / -0.6445` | `-11.30 / -4.21 / 16.3%` | `INSUFFICIENT_SAMPLE` |
| `CF_TREND_FOLLOWING` | `BTCUSDT` | `H1` | `13 / 9 / 11` | `27.27` | `0.754` | `-0.1746` | `6.424` | `25 / -0.1253` | `-0.2264 / -0.2888` | `-0.1055 / -0.3878` | `-9.42 / -2.56 / 32.2%` | `INSUFFICIENT_SAMPLE` |
| `CF_TREND_FOLLOWING` | `ETHUSDT` | `H1` | `14 / 6 / 10` | `30.00` | `0.466` | `-0.4043` | `7.577` | `20 / -0.6569` | `-0.4512 / -0.5085` | `-0.5749 / -0.2418` | `-9.36 / -4.09 / 14.3%` | `INSUFFICIENT_SAMPLE` |
| `CF_BREAKOUT_RETEST` | `BTCUSDT` | `H1` | `8 / 5 / 9` | `22.22` | `0.405` | `-0.5143` | `5.486` | `18 / -0.0037` | `-0.5780 / -0.6564` | `-0.5288 / -0.4280` | `-9.98 / -4.72 / 11.7%` | `INSUFFICIENT_SAMPLE` |
| `CF_BREAKOUT_RETEST` | `ETHUSDT` | `H1` | `8 / 4 / 7` | `57.14` | `2.230` | `+0.5773` | `2.171` | `13 / -0.0503` | `+0.5228 / +0.4563` | `+0.4253 / +0.8212` | `-3.66 / +4.04 / 83.2%` | `INSUFFICIENT_SAMPLE` |
| `CF_PULLBACK_CONTINUATION` | `SOLUSDT` | `H1` | `14 / 9 / 7` | `28.57` | `0.510` | `-0.3901` | `3.378` | `25 / -0.3393` | `-0.4558 / -0.5357` | `-0.1002 / -0.3824` | `-7.78 / -2.78 / 20.9%` | `INSUFFICIENT_SAMPLE` |
| `CF_TREND_FOLLOWING` | `BNBUSDT` | `H1` | `19 / 9 / 7` | `57.14` | `1.626` | `+0.2673` | `2.207` | `23 / -0.2420` | `+0.1969 / +0.1131` | `-0.0153 / +0.2410` | `-3.71 / +1.84 / 69.8%` | `INSUFFICIENT_SAMPLE` |

*(Complete 50-row dataset persisted in SQLite `cf_strategy_validations` and `cf_final_evidence.json`.)*

## 3. Genuine Live Forward Shadow Test Evidence (`7` Complete Cycles)

| Scan ID | Window (UTC) | Duration (ms) | OK / Fail | WS | New / Dedup / Res | Symbols |
|---|---|---|---|---|---|---|
| `cf-34b43cbce8` | `20:10:47` → `20:12:18` | `90,817.6` | `10 / 0` | `True` | `18 / 0 / 0` | Top-10 dynamic universe |
| `cf-7af347d44c` | `20:12:18` → `20:13:40` | `82,298.9` | `10 / 0` | `True` | `7 / 11 / 0` | 10 target contracts |
| `cf-2b5bd538af` | `20:13:44` → `20:15:03` | `79,176.4` | `10 / 0` | `False` | `1 / 18 / 0` | 10 target contracts |
| `cf-039638ccf3` | `20:15:06` → `20:16:14` | `67,464.0` | `10 / 0` | `False` | `18 / 0 / 0` | 10 target contracts (M15 bar rollover) |
| `cf-d7cad297db` | `20:16:14` → `20:18:34` | `140,039.2` | `10 / 0` | `True` | `10 / 9 / 1` | Top-10 dynamic (resolved `cfs-7ea5bb60ab`!) |
| `cf-295ab03f07` | `20:21:08` → `20:22:57` | `109,428.4` | `10 / 0` | `True` | `4 / 16 / 0` | Top-10 dynamic |
| `cf-c91259f0d9` | `20:22:57` → `20:25:03` | `125,612.8` | `10 / 0` | `True` | `1 / 17 / 0` | 10 target contracts |

- **Resolved live shadow outcome:** `1` (`ZECUSDT M15 LONG CF_VOL_EXPANSION`, `cfs-7ea5bb60ab`, `WIN_TP2`, net **`+2.3421R`** after `12.5 bps` est. costs).
- **Still active:** `3` (`ZECUSDT M15 LONG`, 2× `DOGEUSDT M15 LONG`).
- **Operational note:** An earlier client HTTP `POST /api/v1/crypto-futures/backtest` call timed out at `180s` (`httpx.ReadTimeout`), but the backend finished writing all `50/50` rows cleanly. Similarly, `task-11605`'s `POST /scan` hit `120s` `ReadTimeout` because it queued behind background cycle `cf-295ab03f07` holding `_scan_lock`.

## 4. Final Verdict

- **IMPLEMENTED:** Chronological 50/20/30 + embargo backtester, purged 3-fold walk-forward CV, 3-tier cost/slippage/funding stress, `±20%` SL sensitivity, 1,000-iter Monte Carlo bootstrap, and causal live forward tracker.
- **VERIFIED:** `50/50` validation rows persisted; `7` complete 10-symbol live scan cycles (`70/70` symbol evaluations OK, `0` failures); `1` live forward shadow resolution (`ZECUSDT +2.3421R`).
- **PARTIALLY VERIFIED:** Live forward shadow test (`1 / 30` minimum resolved trades); `H1` `1,000`-bar window covers only ~41.7 days (`2026-11-11` → `2026-12-22`), insufficient to span diverse regimes or reach `>= 15–30` OOS trades per family.
- **FAILED:** **No strategy achieved `VALIDATED_OOS` (`0/50`).** Multiple trend/pullback/breakout runs show negative expectancy after realistic costs.
- **NOT TESTED:** Multi-year paginated `klines` validation (`> 1,000` bars), `M15`/`H4` batch validation matrices, survivorship-bias-free delisted contract archives, and derivatives-history backtests.
- **NOT READY FOR LIVE:** Neither profitability nor sample sufficiency is proven.
