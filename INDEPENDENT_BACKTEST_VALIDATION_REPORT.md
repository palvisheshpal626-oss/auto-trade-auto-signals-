# Independent Backtest Validation Report

- **Partitioning:** Strict chronological `60%` Train / `24`-bar purge embargo / `40%` Holdout across real DuckDB `cf_candles` (`62` configs).
- **Zero lookahead:** Every indicator uses strictly `closes[:i]` prior to the decision close `closes[i-1]`.
- **Result:** `3/62` `HISTORICALLY_PROMISING`, `0/62` `INDEPENDENT_VALIDATION_PASSED` (all fail either `<=10%` max DD, `60–70%` win-rate target, or fresh untouched prospective evidence).
- **Regression tests:** `39` suites / `197 passed`.
