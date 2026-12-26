# Remaining Blockers & Evidence

1. **`NO_VALIDATED_ECONOMIC_EDGE` (`FAILED`):** `p43_settlement_ledger` (`n=190`) is `40.00%` WR / `PF 0.7079` (`-29.5269 R`); 10k MC `prob_dd_ge_10pct = 0.9973`.
2. **`CALIBRATED_PROBABILITY_UNAVAILABLE` (`FAILED`):** all 5 purged chronological calibration methods returned `BSS < 0` on `ETHUSDT H1 24h`; `0/14` live predictions calibrated.
3. **`PROSPECTIVE_VALIDATION_PENDING` (`PENDING_REAL_ELAPSED_TIME`):** `0` closed live settlements (`C01` open `+0.372636 USDT` unrealized); `15m`–`30d` checkpoints pending elapsed time.
4. **`Windows 0 MB pagefile` (`OPERATOR_VERIFICATION_REQUIRED`):** enable system-managed pagefile on `C:` (`105.31 GB` free) before heavy `Qlib`/`RD-Agent`/`PySR`+Julia builds.
5. **External Binance WS `@aggTrade`/`@markPrice@1s` (`BLOCKED_EXTERNAL_DEPENDENCY`):** emits `0` frames; `@bookTicker` + `@trade` + REST `/fapi/v1/premiumIndex` operational.
6. **Electron visual, MOTI physical mic/speaker, sleep/reboot, independent human review & India legal review (`OPERATOR_VERIFICATION_REQUIRED`).**
