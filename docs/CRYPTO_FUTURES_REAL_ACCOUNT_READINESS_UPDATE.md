# Crypto Futures Real Account Readiness Update

**Generated UTC:** `2026-12-23T05:27:00Z`  
**Demo Verdict:** **`NOT_READY_FOR_DEMO`**  
**Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**  
**Safety Baseline Preserved:** `mt5_synced_deals = 27`, `m19_trades = 16`, `exch_orders = 0`, `live_trading_enabled = false`, `real_trading_authorized = false`, `shadow_mode = true`.

## 1. Updated 15 Real-Account Readiness Gates

*(Reconciled strictly after tightening Gate #3's single-tail WF rule — note live Gate #1 fluctuated between `PASS` `259/0` and `PARTIAL` `274/1` when 1 transient REST request errored during browser verification.)*

| # | Gate | Status | Evidence |
|---|---|---|---|
| 1 | Reliable live market data | `PARTIAL` / `PASS` | `WS=WS_LIVE`, `REST ok/fail=228/0` (`PASS`) → `274/1` (`PARTIAL` on 1 transient error); `WS reconnect=12` over session |
| 2 | Correct Futures instrument mapping | **`PASS`** | `517` eligible USDⓈ-M USDT perpetuals; `259` `TRADIFI_PERPETUAL` & settling/USDC excluded |
| 3 | Strategy-specific out-of-sample validation | **`FAIL`** | **`0 / 50`** pass tightened `VALIDATED_OOS` (`7` `NEGATIVE_EXPECTANCY`, `3` `FRAGILE_STRESS`, `1` `POSITIVE_BUT_INSUFFICIENT_SAMPLE`, `29` `INSUFFICIENT_SAMPLE`, `10` `NOT_TESTED_NEEDS_DERIVATIVES`) |
| 4 | Realistic trading-cost modelling | **`PASS`** | VIP0 taker `10 bps` RT + dynamic spread slippage + 8h funding stress (`1.0x/1.5x/2.0x`) |
| 5 | Genuine forward-test outcomes | **`NOT_TESTED`** | `resolved_forward_trades = 8` (minimum floor: `>= 30`; promotion target: `60+`) |
| 6 | Positive net expectancy with adequate sample | **`NOT_TESTED`** | `+0.9301R` (`n = 8`, Wilson 95% CI `30.57%–86.32%`) — far too small |
| 7 | Acceptable drawdown | **`NOT_TESTED`** | `max_drawdown_r = 2.0708R` (`n = 8`; historical backtest max DD hit `10.48R–19.94R`!) |
| 8 | Verified position sizing and margin calculations | **`PARTIAL`** | M18 R20 unit-tested; no live/Demo exchange fills |
| 9 | Verified liquidation-distance controls | **`NOT_TESTED`** | Zero leveraged Demo positions opened |
| 10 | Broker-side protective orders | **`PARTIAL`** | `reduceOnly` SL/TP coded; no Demo trigger test |
| 11 | Duplicate-order prevention | **`PASS`** | SQLite unique `dedup_key` + M18 R04 idempotency |
| 12 | Account reconciliation | **`PARTIAL`** | Orchestrator implemented; Demo keys unconfigured |
| 13 | Kill switch | **`PASS`** | `IndependentRiskEngine.kill_switch` verified across venues |
| 14 | Restart and network-failure recovery | **`PASS`** | Hydrated across 3+ restarts (`16` analyses, `105–106` signals, `50` validations, `3` FTS5 reflexions) |
| 15 | Independent safety audit & explicit user approval | **`NOT_READY`** | Permanently locked (`real_trading_authorized = false`) |

## 2. Direct Answers to All 10 Master Questions (Grounded in Live DB)

1. **LONG & SHORT generated:** `105` total (`8` `LONG`, `3` `SHORT`, `94` `WAIT`) at snapshot time (`106` latest SQLite row count).
2. **Profitable outcomes:** **`5`** (`WIN_TP2`, all `LONG`, net `+10.5282R`).
3. **Losses:** **`3`** (`LOSS_SL`: `2` `LONG`, `1` `SHORT`, net `-3.0877R`); `0` `BREAKEVEN`.
4. **Out of 10 resolved signals:** **`6.25` per 10 (scaled)** — **full 10-signal group NOT yet available** (`8` resolved total).
5. **Actual strategy win rates (`SHADOW`):** `CF_VOL_EXPANSION` `75.0%` (`3/4`, **but backtest strongly negative!**), `CF_MOMENTUM` `100.0%` (`2/2`, **backtest BTC `-0.10R`, ETH `wf=-0.12R`!**), `CF_MTF_CONFLUENCE` `0.0%` (`0/2`), all other 7 families `UNAVAILABLE` (`n=0`).
6. **Probability a new signal wins:** **`WIN PROBABILITY: UNAVAILABLE`** (`8 / 30` floor; `60+` + `Brier < 0.25` required).
7. **Strongest validated strategy/symbol/TF:** **None (`0 / 50` `VALIDATED_OOS`).** Closest candidate: `CF_MEAN_REVERSION BTCUSDT H1` (`+0.5797R`, `n=3`, far below sample floor).
8. **Profitable after fees/slippage/funding?** In 8 tiny live shadow trades: `+7.4405R` net (`PF=3.41`). In **`4,500`-bar (`187.5-day`) H1 backtests**: **No — `7` negative expectancy, `3` fragile/WF-negative!**
9. **Which signals should be rejected:** `CF_RANGE_TRADING`, `CF_TREND_FOLLOWING`, `CF_MOMENTUM` (`BTCUSDT`), `CF_PULLBACK_CONTINUATION` (`ETHUSDT`), `CF_VOL_EXPANSION` (both `BTC/ETH` degradation warnings), conflicting `BTWUSDT` simultaneous LONG/SHORT signals, and any unvalidated strategy outside `SHADOW_ONLY`.
10. **Ready for Binance Futures DEMO?** **`NOT_READY_FOR_DEMO`** (`DATA_ONLY` adapter + `0/50` `VALIDATED_OOS` strategies).

## 3. Consolidated Final Verdict

- **IMPLEMENTED:** All Phases 0–13 enhancements (signal audit fixes, causal `BREAKEVEN`/partial-TP/hold-time tracker, `probability_engine.py`, `"10 Mein Se Kitne Profit?"` view, 8 clean-room Fincept modules, bulk DuckDB + paginated 4,500-bar archive, tightened WF gate, UI upgrades, 13 new MOTI intents, separate `DEMO`/`LIVE` verdicts).
- **VERIFIED:** `28/28` backend `pytest` tests (`5` suites), `tsc --noEmit` + `next build` (`27/27` routes), `8/8` live Fincept modules, `13/13` MOTI queries, `36,388` DuckDB candles, `11` scan cycles, browser Tab 4 & Tab 5 (`0` console/HTTP `>= 400` errors), DB backup & `MT5_DEMO` preservation (`27/16/0`).
- **PARTIALLY VERIFIED:** `BNB/SOL/XRP` `4,500`-bar backtests (archived, compute stopped early); `4` legacy Dec 22 rows retain pre-upgrade `hold=0.0/2.8m`; Tab 4 Outcome History caps display at `limit=100`; `WS reconnect=12` over extended run.
- **FAILED:** **Gate #3 (`0/50` `VALIDATED_OOS`)** — no tested OHLCV strategy shows robust multi-fold cost-adjusted edge; `BTWUSDT` multi-strategy conflict reconciliation missing.
- **NOT TESTED:** Authenticated Binance Futures Demo lifecycle, live `n >= 30/60` probability calibration, vectorized `10,000+` bar backtests, derivatives-archive backtests, and VIX/F&G/COT-conditioned entry filters.
- **NOT READY FOR DEMO:** Explicitly `NOT_READY_FOR_DEMO`.
- **NOT READY FOR LIVE:** Explicitly `NOT_READY_FOR_LIVE`.
