# PHASE 02 — PATTERN CAPABILITY REGISTRY

Unified engine: [causal_pattern_engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/causal_pattern_engine.py) (`cf-causal-patterns-v2.0.0`)

- **Candlestick Detectors:** **`61` live `TA-Lib` `CDL*` detectors** (executed on closed candles only).
- **Classical Chart Formations & Traps:** `DOUBLE_TOP`, `DOUBLE_BOTTOM`, `ASCENDING_TRIANGLE`, `DESCENDING_TRIANGLE`, `SYMMETRICAL_TRIANGLE`, `BULL_FLAG`, `BEAR_FLAG`, `RANGE_BREAKOUT`, `RANGE_BREAKDOWN`, `FAILED_BREAKOUT_BULL_TRAP`, `FAILED_BREAKDOWN_BEAR_TRAP`.
- **Market Structure:** Confirmed `SWING_HIGH`/`SWING_LOW` (`pivot_lag=3`), `HH`, `HL`, `LH`, `LL`, `EQH`, `EQL`, `BOS`, `CHoCH`.
- **Support/Resistance & Trendlines:** ATR-width reaction zones + causal ascending support / descending resistance fitted on confirmed swings only.
