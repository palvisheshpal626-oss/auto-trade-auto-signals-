# Transaction Cost Robustness Report

Evaluated across `10 bps` (`1×`), `15 bps` (`1.5×`), `20 bps` (`2×`), and `30 bps` (`3×`) round-trip costs per flip.

- **`30 / 62`** configs remain net-positive at `20 bps` (`2×` cost).
- All Top 10 candidates remain net-positive even at **`30 bps` (`3×` cost)**, confirming lower-turnover breakout/trend strategies absorb realistic fees much better than high-turnover H1 SMA flips.
- `C01` live virtual cost accounting (`virt-100usdt`): gross risk `0.932840` + entry fee `0.024164` + est. exit fee `0.023698` + est. slippage `0.014219` + est. funding buffer `0.004833` = **`0.999753 USDT`** (`within_budget = true` vs `1.00 USDT`).
