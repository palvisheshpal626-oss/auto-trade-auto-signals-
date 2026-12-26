# Economic Expectancy Qualification

- Primary qualification rule: `min_reward_risk = 1.80`, positive conservative expected net value after fees/spread/slippage/funding, valid independent calibration (`BSS > 0`), and `<=10%` portfolio drawdown.
- Live `C01` virtual position (`virt-100usdt`): `planned_net_rr = 1.9574`, cost-inclusive risk **`0.999753 USDT`** (`within_budget = true` vs `1.00 USDT`), **`CALIBRATED_PROBABILITY_UNAVAILABLE`** → remains exploratory paper only (`MANUAL_SIGNAL_NOT_READY`).
- Historical baseline (`p43_settlement_ledger`, `n=190`): mean `-0.1554 R`, `PF 0.7079` → **`ECONOMIC_QUALIFICATION_FAILED`**.
