# PHASE 02 — BASELINE PATTERN AUDIT

- **Base Commit:** `cfc3fe008f5c6d356579e228ed81fa2367447126` (`fix/cf-signal-clarity-and-performance`)
- **Existing Pattern Stack Audited:** [analysis.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/analysis.py) delegates to `app.intelligence.chart_ta.pattern_scanner.detect_patterns_for_candles` and `app.intelligence.smc_pa.swings_structure.{FractalSwingDetector, StructureStateMachine}`.
- **TA-Lib Runtime:** `talib 0.8.4` installed (`61` callable `CDL*` functions verified).
- **Pre-Phase-02 Live Snapshot:** `cf_signals=1,654`, `LONG: 37 TP2 / 34 SL`, `SHORT: 3 TP2 / 36 SL`, `mt5_synced_deals=27`, `m19_trades=16`, `m19_orders=28`, `exch_orders=0`.
