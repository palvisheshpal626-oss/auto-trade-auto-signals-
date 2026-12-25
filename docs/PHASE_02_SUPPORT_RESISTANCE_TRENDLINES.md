# PHASE 02 — SUPPORT RESISTANCE TRENDLINES

- `detect_sr_zones()` clusters confirmed swings into ATR-width zones (`zone_half = max(0.35 * ATR, 0.15% * price)`), tracking touches, last touch timestamp, and percentage distance from price.
- `detect_causal_trendlines()` fits ascending support / descending resistance strictly from confirmed past swings (zero future pivots).
- Live `H1` counts (`2026-12-25T03:00Z`): `BTC (5S/3R/1TL)`, `ETH (2S/4R/0TL)`, `SOL (3S/3R/0TL)`, `BNB (4S/5R/2TL)`, `XRP (4S/4R/1TL)`.
