# Phase 17 — Data Integrity

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


- All 10 major datasets (`5 majors x H1/H4`) loaded ordered by `open_time_ms ASC`, closed candles only (`is_closed=True`), and fingerprinted with deterministic SHA-256 hashes.
- Earlier Phase 01 `data_quality.py` checks remain enforced and pass in the regression suite.
- No future timestamps, missing OHLCV fields, or mixed Spot/Futures streams were used.
