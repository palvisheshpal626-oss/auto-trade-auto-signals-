# PHASE 03 — FVG AND IMBALANCE ENGINE

- Causal 3-candle `detect_fvgs_and_bpr()` available strictly after candle 3 closes, with minimum `0.15 * ATR` size filter, midpoint/fill-percentage tracking (`OPEN`, `PARTIALLY_FILLED`, `MIDPOINT_REACHED`, `FULLY_FILLED`), and overlapping `BPR` detection.
- Live `H1` open FVGs (`2026-12-25T03:00Z`): `BTC: 4`, `ETH: 2`, `SOL: 3`, `BNB: 3`, `XRP: 6` (`0` active BPRs).
