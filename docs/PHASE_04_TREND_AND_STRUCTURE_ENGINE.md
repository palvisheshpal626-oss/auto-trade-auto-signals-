# PHASE 04 — TREND AND STRUCTURE ENGINE

- Per-timeframe trend classifier (`STRONG_BULLISH`, `BULLISH`, `NEUTRAL`, `BEARISH`, `STRONG_BEARISH`, `DATA_UNAVAILABLE`) combines close vs EMA21, EMA21 vs EMA50, and 5-bar EMA21 slope into `[-1, +1]`.
- Integrates Phase 02 confirmed swing `structure_tag` (`HH/HL/LH/LL`) and Phase 03 `structure.bias` per timeframe.
