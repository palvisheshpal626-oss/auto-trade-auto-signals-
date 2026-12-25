# Crypto Futures Multi-Timeframe Analysis Report

**Generated UTC:** `2026-12-22T20:36:00Z`  
**Evidence Sources:** Live post-fix `BTCUSDT` 8-TF call (`task-11717`, `2026-12-22T20:34:55Z`), `cf_final_evidence.json` (`BTCUSDT` & `ETHUSDT` 8-TF checks, `2026-12-22T20:29Z`), and `pytest` (`task-11713`: `22 passed`).  
**Module:** `backend/app/crypto_futures/analysis.py` (`FuturesTechnicalAnalyzer`)

## 1. Reused Existing Engines (Zero Duplication)

- **M03/M04 Indicators & S/R:** `IndicatorEngine`, `SupportResistanceEngine`
- **M03/M04 Patterns:** `detect_patterns_for_candles()` (persisted non-destructively into `mm_detected_patterns`, total `4,038` rows)
- **M05/M06 SMC & Price Action:** `FractalSwingDetector`, `StructureStateMachine`, `DisplacementDetector`, `OrderBlockEngine`, `FVGEngine`, `LiquidityEngine`, `PremiumDiscountEngine`
- **M08 Volume Profile:** `VolumeProfileEngine`
- **Added specifically for Crypto Futures:** Relative Volume (`RVOL`), annualized realized volatility, 8-TF top-down synthesis with explicit non-independence disclosure, and 10-label `FuturesRegime` classifier mapped to eligible strategy families.

## 2. Runtime Defects Caught & Repaired During Verification

Inspecting the raw live JSON payload (instead of relying on HTTP `200`) uncovered three silent integration bugs inside `analysis.py` — all fixed and re-verified live on `BTCUSDT` M15 (`task-11717`):

1. **M04 indicator key mismatch (`macd`, `adx14`, `bb_middle`, `bb_width_pct`, `stoch_k` were `null`):** `IndicatorEngine` stores primary series under `"value"`, not `"macd"` / `"adx"` / `"middle"` / `"k"`. Fixed to `"value"`.
2. **M08 Volume Profile (`poc`, `vah`, `val` were `null`):** `VolumeProfileEngine.build()` reads `tick_volume`, whereas `futures_to_normalized()` sets `tick_volume=0` to avoid fabricating MT5-style tick counts. Fixed locally by passing `real_volume` copies only to `vp_engine.build()`, leaving `tick_volume=0` intact elsewhere.
3. **M05/M06 SMC runtime errors:** `FVGEngine.detect()` does not accept `tier=`; `LiquidityEngine` exposes `map_pools()` + `detect_sweeps()` (not `.detect()`); `PremiumDiscountEngine` exposes `.calculate()` (not `.compute()`); `SMCZone` uses `lower_price`/`upper_price`; `StructureEvent` uses `broken_level`/`event_timestamp_utc`; `event_type` is already a `str`. Fixed with `_ev()` safe enum/string helper.

## 3. All 8 Timeframes Verified Live (`M1, M5, M15, M30, H1, H4, D1, W1`)

Captured via `GET /api/v1/crypto-futures/symbols/{SYMBOL}?live=true&timeframes=M1,M5,M15,M30,H1,H4,D1,W1`:

| Symbol | Data State / Transport | Closed Bars per TF (`M1..W1`) | Candle Errors | HTF / ITF / LTF | Overall Alignment | Regime | Patterns (Tot / Conf) |
|---|---|---|---|---|---|---|---|
| `BTCUSDT` | `LIVE` / `WS_LIVE` | `200` on all 8 TFs | `{}` | `BEARISH / NEUTRAL / BULLISH` | `MIXED` (`conflicting=True`, `2/4`) | `RANGING` | `21 / 13` |
| `ETHUSDT` | `LIVE` / `WS_LIVE` | `200` on all 8 TFs | `{}` | `BEARISH / NEUTRAL / BULLISH` | `MIXED` (`conflicting=True`, `2/4`) | `RANGING` | `26 / 19` |

*(Non-independence disclosure is emitted on every `MTFAnalysisResult`: overlapping lower/higher timeframe windows are correlated, not statistically independent confirmations.)*

## 4. Live Post-Fix `BTCUSDT` M15 Indicators, Volume Profile & SMC (`task-11717`)

**Indicators & Volatility (Closed Bars Only — Zero Nulls):**
- `RSI(14)`: `78.92`
- `MACD`: `109.279281`
- `ADX(14)`: `16.38`
- `Bollinger Middle (20, 2)`: `45,332.395` | `BB Width %`: `2.906%`
- `Stochastic %K`: `94.96`
- `Relative Volume (RVOL)`: `6.956`
- `Realized Annualized Vol`: `83.79%`
- **Volume Profile (Exchange Real Volume):** `POC = 44,770.729167` | `VAH = 45,430.508333` | `VAL = 44,770.729167`

**Smart Money / Price Action (`smc_summary`, Zero Errors):**
- `external_trend`: **`BULLISH`** | `swing_structure`: **`HH/LL`**
- `bos_count`: **`8`** (`latest_bos`: `BEARISH @ 45,275.1`, `2026-12-22T11:45:00+00:00`)
- `choch_count`: **`3`** (`latest_choch`: `BEARISH @ 45,038.6`, `2026-12-22T17:15:00+00:00`)
- `active_order_blocks`: **`1`** (`latest_ob`: `BULLISH 45,405.5–45,424.8`, `FRESH`, `2026-12-22T20:15:00+00:00`)
- `active_fvgs`: **`7`** (`latest_fvg`: `BULLISH 45,377.1–45,405.5`, `FRESH`, `2026-12-22T20:00:00+00:00`)
- `breaker_blocks`: **`2`** | `eqh_pools`: **`1`** | `eql_pools`: **`0`**
- `liquidity_sweeps`: **`4`** (`latest_sweep`: `SELL_SIDE_SWEEP @ 44,786.0`, `2026-12-22T05:30:00+00:00`)
- `premium_discount_zone`: **`PREMIUM`**
- **Disclaimer:** *"Order blocks and FVG zones are OHLCV-derived price structures, not verified institutional orders."*

**Live MOTI `CF_MARKET_STRUCTURE` Confirmation (`2026-12-22T20:34:55Z`, from persisted `cf_symbol_analyses`):**
> *"Hi Vishesh! BTCUSDT USD-M Futures market structure (2026-12-22T20:34:55Z): regime RANGING, MTF MIXED (HTF=BEARISH, ITF=BULLISH, LTF=BULLISH), SMC trend BULLISH (LH/HL), BOS=6, CHoCH=4, active OBs=2, FVGs=7."*

## 5. 10-Label Market Regime Classifier (`FuturesRegime`)

Implemented labels: `STRONG_UPTREND`, `UPTREND`, `STRONG_DOWNTREND`, `DOWNTREND`, `RANGING`, `HIGH_VOLATILITY`, `LOW_VOLATILITY`, `BREAKOUT`, `REVERSAL`, `UNCERTAIN`.
- Live regimes observed across the 59 persisted signals: `RANGING` (`40`), `BREAKOUT` (`10`), `UNCERTAIN` (`5`), `LOW_VOLATILITY` (`2`), `REVERSAL` (`2`).
- `UNCERTAIN` strictly permits `0` strategy families (`[]`), blocking forced trades.

## 6. Final Verdict

- **IMPLEMENTED:** 8-TF top-down analysis, M03–M08 reuse, Volume Profile, RVOL, realized vol, SMC/PA with candle timestamps & disclaimers, 10-label regime classifier, and closed-bar anti-lookahead filter.
- **VERIFIED:** All 8 TFs (`200` closed bars each, `0` errors) on `BTCUSDT` and `ETHUSDT`; post-fix live indicators, Volume Profile, SMC zones, and MOTI `CF_MARKET_STRUCTURE` verified cleanly (`task-11717`); `test_analysis_excludes_unclosed_candles_and_classifies_regime` passed (`pytest`: `22 passed`).
- **PARTIALLY VERIFIED:** Live 16-symbol table rows in SQLite `cf_symbol_analyses` still reflect earlier pre-fix cycle rows for symbols not yet re-scanned after the `20:34Z` restart (they self-heal automatically on subsequent 180s background cycles; `BTCUSDT` already refreshed via live call & Cycle #8).
- **FAILED:** None after `analysis.py` key/signature repairs (prior `FVGEngine.detect()` `tier=` error and null indicators/VP were diagnosed and fixed).
- **NOT TESTED:** Full 8-TF scan across all `517` contracts simultaneously; historical point-in-time replay of pattern detection accuracy.
- **NOT READY FOR LIVE:** Technical/MTF indicators describe current structure; they do not establish forward trading edge alone.
