# PHASE 02 — FALSE PATTERN DETECTION

- Causal trap detectors implemented in [causal_pattern_engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/crypto_futures/causal_pattern_engine.py): `FAILED_BREAKOUT_BULL_TRAP` and `FAILED_BREAKDOWN_BEAR_TRAP` (wick pierces 20-bar high/low and closes back inside).
- Real DuckDB `H1`+`H4` `1.0x` cost results (`15 bps`):
  - `FAILED_BREAKOUT_BULL_TRAP` (`n=1,387`): `36.16%` WR, `-0.0898R`, `PF 0.873`, `maxDD 133.38R`
  - `FAILED_BREAKDOWN_BEAR_TRAP` (`n=1,420`): `34.58%` WR, `-0.1552R`, `PF 0.782`, `maxDD 229.93R`
- Strictly causal: verified by `test_prefix_invariance_and_trap_detection` and DuckDB `prefix_invariant_pass = true`.
