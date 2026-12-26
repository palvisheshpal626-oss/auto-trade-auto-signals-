# Economic Probability Dataset Report

- **Source:** Real DuckDB `cf_candles` (`ETHUSDT` `H1`), `24`-hour forward net return (`20 bps` RT cost).
- **Purge & Embargo:** `24` bars strictly enforced between every split.
- **Partitions:** `train_n = 7,479` (`base_rate = 0.4787`) | `cal_fit_n = 3,715` | `eval_n = 3,716` (`base_rate = 0.4502`).
- **Live SQLite `p43_settlement_ledger`:** `190` rows (`NOT_TRIGGERED=120`, `LOSS=35`, `WIN=32`, `BREAK_EVEN=3`).
- **Live SQLite `shadow_live_predictions`:** `14` rows (`PENDING_MATURITY=14`, `calibrated_probability=null`).
