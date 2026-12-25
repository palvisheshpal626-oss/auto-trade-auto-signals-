# PHASE 02 — CANDLESTICK ENGINE

- Implemented `compute_candle_geometry()` in [causal_pattern_engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/causal_pattern_engine.py): body/range, upper/lower wick ratios, wick-to-body, close position, ATR-normalized body & range, RVOL, zero-range & near-zero-body safe guards.
- Integrated all `61` live `TA-Lib` `CDL*` detectors on closed candles only (zero future leakage).
- Verified live on `BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`, `XRPUSDT` (`2026-12-25T03:00Z`).
