# PHASE 02 — CHART FORMATION ENGINE

- Implemented deterministic causal detectors in [causal_pattern_engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/causal_pattern_engine.py):
  - `DOUBLE_TOP` / `DOUBLE_BOTTOM` (confirmed strictly by neckline close).
  - `ASCENDING_TRIANGLE` / `DESCENDING_TRIANGLE` / `SYMMETRICAL_TRIANGLE`.
  - `BULL_FLAG` / `BEAR_FLAG` (impulse + tight ATR-normalized consolidation).
  - `RANGE_BREAKOUT` / `RANGE_BREAKDOWN` (20-bar closed-candle breaks).
- Live verified (`2026-12-25T03:00Z`): `BNBUSDT` detected `SYMMETRICAL_TRIANGLE` (`FORMING`, `q=55.0`); `XRPUSDT` detected `BULL_FLAG` (`WAITING_FOR_CONFIRMATION`, `q=74.0`).
