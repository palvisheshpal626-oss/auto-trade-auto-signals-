# Position Sizing & Margin Validation

- **Status:** **`VERIFIED_PASS`**.
- Exact `Decimal` floor rounding to exchange `step_size` (`0.001`) enforced; `C01` (`virt-100usdt`): `qty = 0.031`, `notional = 48.3281 USDT`, `gross_risk = 0.932840`, `entry_fee = 0.024164`, `est_exit_fee = 0.023698`, `est_slippage = 0.014219`, `est_funding = 0.004833`, total reserved economic risk = **`0.999753 USDT`** (≤ `1.00 USDT` 1% budget).
