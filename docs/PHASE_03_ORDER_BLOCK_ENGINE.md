# PHASE 03 — ORDER BLOCK ENGINE

- `detect_order_blocks_and_breakers()` detects last opposing candle before `STRONG_DISPLACEMENT` or `EXHAUSTION_CANDIDATE`, tracking `FRESH`, `PARTIALLY_MITIGATED`, `INVALIDATED`, and `POTENTIAL_BREAKER`.
- Explicitly tagged as a price-action hypothesis, not proof of institutional order placement.
- Live `H1` (`2026-12-25T03:00Z`): `SOLUSDT` had `1` active order block.
