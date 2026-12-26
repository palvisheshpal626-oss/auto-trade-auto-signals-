# Probability Calibration Forensic Audit

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Baseline commit:** `544c560`
- **Live SQLite `shadow_live_predictions`:** `14` total, `14` `PENDING_MATURITY`, **`0` with `calibrated_probability IS NOT NULL`**.
- **Root cause:** No independent matured economic outcomes exist yet for `C01`–`C06`, and raw simple-feature model scores fail Brier skill on purged chronological evaluation (`BSS < 0`).
- **Fail-closed output enforced:** **`CALIBRATED_PROBABILITY_UNAVAILABLE`** | **`WAIT — MANUAL_SIGNAL_NOT_READY`**.

## Frozen `shadow_v1` Model Artifacts (`data/models/shadow_v1/`)

| File | Size (bytes) | SHA-256 | Classification |
|---|---:|---|---|
| `catboost_eth_h1.cbm` | `33,624` | `a822376a8d88c9b500fb3da4210033a8d333f071dfb3e0e0afc31f9c6555f153` | `PROSPECTIVE_CALIBRATION_PENDING` |
| `lgbm_eth_h1.joblib` | `58,133` | `6890a16b75dc9971e773873f60645c299bec79e8c374e182b242d85acd7f9bd6` | `PROSPECTIVE_CALIBRATION_PENDING` |
| `logreg_eth_h1.joblib` | `896` | `dfbaa3ca6fc4fcb9ede975e8e4948ea74cf4096184c6621f10cd9f1cd26affba` | `PROSPECTIVE_CALIBRATION_PENDING` |
| `xgb_eth_h1.joblib` | `79,203` | `bd9fdeefb6573342e746469551eab2336acbd20bff7efb7913dbb6a67b44cc93` | `PROSPECTIVE_CALIBRATION_PENDING` |
