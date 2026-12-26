# Final Manual Trading Signal Acceptance

**Generated UTC:** `2026-12-26T06:22:07.690882+00:00`  
**Recovery Commit Baseline:** `f2f91c7` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Overall Acceptance Status:** **`MANUAL_SIGNAL_NOT_READY`** (`NO_VALIDATED_CHAMPION` / `NO_VALIDATED_ECONOMIC_EDGE` / Live signal: **`WAIT`**)

## Verdict: **`MANUAL_SIGNAL_NOT_READY`** (`WAIT`)

### Verified Improvements Completed
1. **4/4 missing libraries installed** (`catboost 1.2.10` functionally tested, `cryptofeed 3.0.5`, `nautilus_trader 1.231.0`, `hftbacktest 2.4.4`).
2. **Exact `Decimal` sizing fixed & regression-tested** (`BTCUSDT` `100 USDT` now correctly returns `WAIT` because `min_valid_qty=0.002` requires `195.842 USDT` before costs / `205.6341 USDT` after 10 bps).
3. **`45.71%` vs `48.57%` `TIME_EXIT` discrepancy reconciled** to the exact 2 `BREAK_EVEN` tolerance rows (`KSMUSDT +0.0048R`, `ANIMEUSDT +0.0173R`).
4. **Strongest genuine exploratory leads isolated:**
   - **`ETHUSDT H1 CatBoost`** (`AUC=0.5526`, `BSS=+0.01208`, `+41.88 bps` net @ 10 bps) & **`LightGBM`** (`AUC=0.5508`, `BSS=+0.01145`, monotonic coverage top `1%` to `30%`).
   - **`D1 TREND_CONT_SHORT`** on **`BTCUSDT`** (`+53.99 bps` alpha vs uncond SHORT) and **`ETHUSDT`** (`+88.16 bps` alpha vs uncond SHORT) — 3 other coins (`BNB`, `XRP`, `SOL`) were bearish beta only.

### Remaining Mandatory Blockers
- Multi-regime prospective SHADOW validation (50 unique weeks historically; only 5 immutable prospective snapshots so far).
- Independent human review, legal/venue eligibility review (India), Electron desktop sign-off, and physical MOTI audio check.
