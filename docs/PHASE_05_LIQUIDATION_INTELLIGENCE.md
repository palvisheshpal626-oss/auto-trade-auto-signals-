# PHASE 05 — LIQUIDATION INTELLIGENCE

- `map_liquidation_side()` enforces exact side semantics: forced `SELL` ⇒ `LONG_LIQUIDATED`; forced `BUY` ⇒ `SHORT_LIQUIDATED`.
- Explicit limitation recorded on every payload: public `forceOrder` streams may be sampled/incomplete (`4,277` observed rows in DuckDB backup).
