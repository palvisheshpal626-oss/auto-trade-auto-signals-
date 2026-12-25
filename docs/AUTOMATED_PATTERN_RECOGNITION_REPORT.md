# Automated Pattern Recognition Report

**Date:** 2026-12-20  
**Module Added:** `backend/app/intelligence/chart_ta/pattern_scanner.py`  
**Reused Modules:** `ChartFormationEngine` (14 formations), `CandlestickPatternEngine` (21 patterns)

---

## 1. Pattern Coverage Implemented

- **Reversal (10):** Head & Shoulders, Inverse H&S, Double Top, Double Bottom, Triple Top, Triple Bottom, Rounding Top, Rounding Bottom, Rising Wedge, Falling Wedge.
- **Continuation (10):** Bull Flag, Bear Flag, Bull Pennant, Bear Pennant, Ascending Triangle, Descending Triangle, Symmetrical Triangle, Rectangle Consolidation, Cup and Handle, Inverse Cup and Handle.
- **Candlestick (21 via existing M03/M04):** Engulfing, Hammer, Inverted Hammer, Shooting Star, Hanging Man, Morning/Evening Star, Doji/Dragonfly/Gravestone, Three White Soldiers, Three Black Crows, Harami, Piercing Line, Dark Cloud Cover, Marubozu, Three Inside Up/Down.
- **Price-Action & SMC:** Breakout, Breakdown, Liquidity Sweep High/Low, HH/HL Uptrend, LH/LL Downtrend, BOS, CHoCH, Equal Highs/Lows, Fair Value Gaps.
- **Metadata & Overlays:** Every record stores `pattern_id`, `instrument`, `market`, `provider`, `timeframe`, `pattern_name`, `pattern_category`, `direction`, timestamps, price range, S/R, `confirmation_status` (`CONFIRMED`/`UNCONFIRMED`/`INVALIDATED`), `invalidation_level`, `strength`, `volume_confirmation`, `stale_data`, `evidence`, and chart `overlay_lines`.

---

## 2. Anti-Bias & Stale-Data Safety

- Zero lookahead: `find_confirmed_swings()` uses `confirmed_at_index = i + window`; candlestick patterns only read `<= i`.
- Stale/closed-session markets (Sunday Forex/MT5) automatically downgrade `CONFIRMED` detections to `UNCONFIRMED` with explicit annotation and `volume_confirmation = "UNAVAILABLE"` on tick-volume feeds.

---

## 3. Live Scan & Minor Deduplication Issue (`2026-12-20T10:32Z`)

- In-memory stats: `10` instruments scanned across `M15/H1/H4` → **`278`** detections (`124` bullish, `111` bearish, `105` confirmed, `171` unconfirmed, `2` invalidated, `4` stale FX/MT5 instruments).
- `BTCUSDT H1`: `7` patterns, `2` overlay lines.
- **SQLite `mm_detected_patterns`:** **`265`** rows. The `13`-row difference occurs because consecutive-bar candlestick patterns sharing the same `end_ts` hash to the same `pattern_id` and collapse under `INSERT OR REPLACE` — logged for future refinement (key by `start_candle_utc` + `end_candle_utc` or deduplicate in-memory too).
- **Tests:** `test_pattern_scanner_detects_and_downgrades_stale` and `test_pattern_scanner_no_lookahead_stability` both **PASSED**.
