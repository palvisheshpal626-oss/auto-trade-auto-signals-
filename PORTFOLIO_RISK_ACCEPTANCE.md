# Portfolio Risk Acceptance

- **Status:** **`VERIFIED_PASS`** (M18 virtual risk controls & shared-symbol exposure deduplication).
- `C02` and `C05` predicting the same `ETHUSDT` H1 setup as `C01` were explicitly **`DEFERRED_SHARED_SYMBOL_EXPOSURE`** (`duplicate_open_fills_same_symbol = 0`, `duplicate_risk_reservations = 0`).
- `max_risk_per_trade <= 1%`, `min_reward_risk >= 1.80`, `execution_allowed = false`.
