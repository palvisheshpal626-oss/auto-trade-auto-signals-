# PHASE 03 — PREMIUM DISCOUNT OTE

- `compute_dealing_range()` computes equilibrium (`50%`), `PREMIUM`/`EXTREME_PREMIUM`, `DISCOUNT`/`EXTREME_DISCOUNT`, and `OTE` (`0.62–0.79`) zones from confirmed swings.
- Live `H1` (`2026-12-25T03:00Z`): `BTC: PREMIUM (66.38%)`, `ETH: EQUILIBRIUM (49.62%)`, `SOL: PREMIUM (70.96%)`, `BNB: EXTREME_PREMIUM (104.98%)`, `XRP: PREMIUM (55.85%)`.
- **Honest Ablation Result:** Adding premium/discount filter on top of sweep+displacement slightly reduced expectancy (`-0.0322R → -0.0399R`, `n=255`).
