# PHASE 02 — MARKET STRUCTURE ENGINE

- Implemented `detect_confirmed_swings()` (`pivot_lag=3`) and `classify_market_structure()` in [causal_pattern_engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/causal_pattern_engine.py).
- Every pivot at `k` is ONLY emitted at `confirmation_idx = k + pivot_lag` with explicit `confirmation_ts` — never backdated.
- Live `H1` structure (`2026-12-25T03:00Z`): `BTCUSDT: HH/HL (BULLISH)`, `ETHUSDT: HH/LL (BULLISH_TRANSITION)`, `SOLUSDT: HH/LL (BULLISH_TRANSITION)`, `BNBUSDT: LH/HL (BULLISH_TRANSITION)`, `XRPUSDT: HH/HL (BULLISH)`.
