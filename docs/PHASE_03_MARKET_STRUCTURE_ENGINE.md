# PHASE 03 — MARKET STRUCTURE ENGINE

- Directly reuses Phase 02 `detect_confirmed_swings()` (`pivot_lag=3`) and `classify_market_structure()`.
- Adds `MSS` (Market Structure Shift) = confirmed liquidity sweep + aligned displacement.
- Zero backdated pivots; verified `prefix_invariant_pass = true` on `BTCUSDT` H1 (`+60` future bars appended).
