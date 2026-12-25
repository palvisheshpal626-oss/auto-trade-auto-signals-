# PHASE 03 — LIQUIDITY SWEEP INTELLIGENCE

- `detect_liquidity_sweeps()` distinguishes `CONFIRMED_SWEEP` (wick beyond confirmed swing + close reclaimed inside) from `LIQUIDITY_BREAKOUT` (close beyond level).
- Live `H1` scan (`2026-12-25T03:00Z`): `BNBUSDT` detected `1` sweep/breakout interaction; `BTC/ETH/SOL/XRP` had `0`.
- Raw sweep research (`n=4,480` DuckDB events): `34.80%` WR, `-0.1397R`, `PF 0.805` (`1.0x` cost).
