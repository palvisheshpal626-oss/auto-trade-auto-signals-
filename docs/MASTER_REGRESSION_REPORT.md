# MASTER REGRESSION REPORT

**Generated:** 2026-12-23 UTC  
**Python Backend Runtime:** `Python 3.13.17` (`E:\AI tool for tr\backend\.venv\Scripts\python.exe`)

## 1. Automated `pytest` Results

Command executed across all 13 crypto futures, exchange execution, Phase 18–20, and Master Directive suites:

- `tests/test_crypto_futures_engine.py`
- `tests/test_exchange_execution_architecture.py`
- `tests/test_master_directive.py` *(5 new tests: adaptive TTL scaling, missed TP2 replay, conservative SL-first same-bar tie-break, time-exit/empty data, exact metrics)*
- `tests/test_phase18_1_crypto_opportunities.py`
- `tests/test_phase18_2_intelligence.py`
- `tests/test_phase19_1_intelligence.py`
- `tests/test_phase19_2_validation.py`
- `tests/test_phase19_3_acceptance.py`
- `tests/test_phase20_1_research.py`
- `tests/test_phase20_2_1_leak_fix.py`
- `tests/test_phase20_2_2_opt.py`
- `tests/test_phase20_2_3_forensics.py`
- `tests/test_phase20_2_ml.py`

**Result:** **`49 passed, 0 failed, 1 warning in 15.53s`** (warning: upstream `sklearn 1.10` deprecation notice `'C'` → `alpha` in `LogisticRegression`).

## 2. Historical & Safety Regression Checks

| Check | Before | After | Status |
|---|---:|---:|---|
| `mt5_synced_deals` | 27 | 27 | **PASS (preserved)** |
| `m19_trades` | 16 | 16 | **PASS (preserved)** |
| `m19_orders` | 28 | 28 | **PASS (preserved)** |
| `exch_orders` | 0 | 0 | **PASS (preserved)** |
| `cf_signals` mutated by settlement audit | — | No (`cf_expired_signal_settlements` is separate) | **PASS** |
| SQLite pre-change backup | — | `E:\AI tool for tr\data\backups\pre_master_20261223_213023\trading_system.db` (`157,376,512` B) | **PASS** |
| Live HTTP `universe-screen` | — | `HTTP 200` (`3,310` B) | **PASS** |
