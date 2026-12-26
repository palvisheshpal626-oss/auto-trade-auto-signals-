# Frozen DEV-Derived Selection Thresholds (All 4 ML Models)

**Generated UTC:** `2026-12-26T06:34:04.514598+00:00`  
**Baseline Commit:** `032c62b` (`fix/cf-signal-clarity-and-performance`)  
**Safety Lock:** `shadow_mode=True`, `live_trading_enabled=False`, `real_trading_authorized=False`, `auto_promotion_applied=False`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`  
**Status:** **`MANUAL_SIGNAL_NOT_READY`** | Signal: **`WAIT`**

Separate development-only thresholds computed strictly on the 70% chronological DEV split (including recovered **`top15_q85`**; zero OOS peeking):

| Model | Top 1% (`q99`) | Top 5% (`q95`) | Top 10% (`q90`) | Top 15% (`q85`) | Top 20% (`q80`) | Top 30% (`q70`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `C01_CatBoost` | 0.675326 | 0.589407 | 0.562101 | 0.545874 | 0.533904 | 0.519975 |
| `C02_LightGBM` | 0.790544 | 0.599736 | 0.570502 | 0.553154 | 0.542798 | 0.526942 |
| `C05_XGBoost` | 0.730378 | 0.576374 | 0.552977 | 0.539961 | 0.525092 | 0.518705 |
| `C06_LogReg` | 0.536696 | 0.528911 | 0.525131 | 0.522116 | 0.51953 | 0.514958 |
