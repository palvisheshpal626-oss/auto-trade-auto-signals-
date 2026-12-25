# PHASE 03 — LIQUIDITY MAPPING ENGINE

- `detect_liquidity_map()` builds `BSL`/`SSL` zones with adaptive `EQH`/`EQL` tolerance (`max(0.25 * ATR, 0.125% * price)`), distance in `%` and `ATR`, and touch counts.
- Explicitly tagged **`INFERRED_PRICE_ACTION_LIQUIDITY`** (never claims hidden stop-order quantities).
- Live `H1` (`2026-12-25T03:00Z`): `BTC BSL 49,580 / SSL 48,175.2`; `ETH BSL 1,558.7 / SSL 1,555.54`; `SOL BSL 61.59 / SSL 60.17`; `BNB BSL 465.43 / SSL 456.42`; `XRP BSL 0.80155 / SSL 0.7914`.
