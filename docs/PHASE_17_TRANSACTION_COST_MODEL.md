# Phase 17 — Transaction Cost Model

**Validator Version:** `cf-independent-validator-v17.0.0`
**Generated (UTC):** `2026-12-25T05:11:29.333016+00:00`
**Execution Mode:** `SHADOW / DATA_ONLY` (`live_trading_enabled = false`, `real_trading_authorized = false`, `min_reward_risk = 1.80`)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**80% Win-Rate Target Status:** **`TARGET_NOT_ACHIEVED`**
**Holdout Status:** **`HOLDOUT_PREVIOUSLY_INSPECTED`**


Base model (`binance-usdm-vip0-base`):
- Round-trip fee: **`10.0 bps`** (5 bps taker entry + 5 bps taker exit)
- Round-trip slippage: **`4.0 bps`** (2 bps entry + 2 bps exit)
- Funding rate proxy: **`1.0 bps / 8h`**
- Stress multipliers: **`1.0x`, `1.5x`, `2.0x`, `3.0x`** (`14/21/28/42 bps` RT + scaled funding)
- Realized average cost drag across pooled OOS trades: **`0.1228R`** (`H1=0.1365R`, `H4=0.083R`).
