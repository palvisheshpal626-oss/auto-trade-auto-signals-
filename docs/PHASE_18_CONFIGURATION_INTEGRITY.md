# Phase 18 Configuration Integrity

**Validator Version:** `cf-prospective-validator-v18.0.0`
**Generated (UTC):** `2026-12-25T05:16:07.256006+00:00`
**Git Commit:** `e1d17339b73e298951b54e8abff5150df81141c3`
**Campaign ID:** `p18-exploratory_-55c86881` (`EXPLORATORY_SHADOW`)
**Campaign Status:** **`WAITING_FOR_ELIGIBLE_CHALLENGER`**
**Phase 17 Entry Gate:** **`NO_ELIGIBLE_CHALLENGER`**
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Demo Readiness:** **`NOT_READY_FOR_DEMO`**
**Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**


## Mutation Detection
Implemented in `detect_config_mutation()` (`backend/app/crypto_futures/prospective_validator.py`). Any SHA-256 mismatch immediately recommends `PAUSED` and records changed keys.

| Artifact Key | SHA-256 |
| --- | --- |
| strategy_hash | `ddc10f7ef70ba0c858a285b9a00854ccc184b07f9dc758a37f345ddaf3087e1b` |
| model_hash | `ba3e7a38df5e491b66c5302d3046525d74774b4291996e9e89fc7e8624f6645c` |
| feature_schema_hash | `b930a185e5051dad295d74ca5496db462a124ee1ecc37860c3188ac8085bf2d1` |
| calibration_hash | `c56ad7c63c91528b1c08ff0a608ab7f63c77b60f23d2f5d0dc176fea4deec51a` |
| entry_policy_hash | `40cc5a795ed11ddf62b0182ca02627d30f0d9bebc6e09590b198a17e4bd9fde5` |
| exit_policy_hash | `4f605e4cda76fb89f7f276264eea7095aef44d22847a6641e52ad8957ae110a3` |
| risk_configuration_hash | `c93d2d40d43e0298f5db8527092126f601d941aba4a3a07e63aa37d984be1572` |
| execution_assumption_hash | `c77f8f5703932c180d7f34a8bebf34b1b8012c2c4afd33051e30cac758b8bbed` |
