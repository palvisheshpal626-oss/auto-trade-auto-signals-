# Signal Engine Actual Repair Report

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `407eb88`
**Verification:** `pytest -k "crypto_futures or probability or calibration or p43 or phase18"` → **`56 passed, 478 deselected, 2 warnings in 23.18s`**

## 1. Actual Backend Repairs Implemented

### 1.1 Fixed False `CALIBRATED` Status (`backend/app/crypto_futures/probability_engine.py`)
- **Root cause:** Line `400` previously checked `if n >= promoted_min and brier < 0.25:`. A useless constant base-rate predictor (`p=0.4045`) yields `brier = 0.2409 < 0.25`, falsely stamping `"CALIBRATED"` even when Brier Skill Score is negative (`BSS < 0`).
- **Fix:** Now computes `brier_ref` from the training base rate and `brier_skill_score = 1.0 - (brier / brier_ref)`. Sets `status = "CALIBRATED"` and `calibrated_probability_available = True` **only when `n >= promoted_min and brier < 0.25 and bss > 0.0`**. Otherwise returns **`CALIBRATED_PROBABILITY_UNAVAILABLE`** with `calibrated_probability_available = False` and exact `BSS` in `reason`.

### 1.2 Scanner Bottleneck Improvement (`backend/app/crypto_futures/engine.py`)
- Raised `ws_max_symbols`: **`12 → 36`** (3× more live WebSocket subscriptions).
- Raised background `run_scan_cycle(max_symbols=...)`: **`10 → 20`** (2× faster full-universe sweep while keeping concurrency bounded).
- *Note:* Frozen `STRATEGY_REGISTRY` v1.0.0 strategies remain untouched; `STRATEGY_V2_RESEARCH_PARAMS` (`strategies.py:640–650`) already defines versioned `tp1_r: 1.85–1.90` research parameter sets.
- *Measurement note:* Live 3-cycle post-restart latency/RAM benchmark requires backend restart (`AITradingTerminal_ShadowSupervisor` was preserved running without forced interruption).

## 2. `XRPUSDT H1 SHORT_ONLY` Cost Stress (`1× / 1.5× / 2× / 3×`, SL-First, Next-Bar Open)

| Variant | Cost (bps RT) | Trades | Win Rate | Profit Factor | Cum Return | Max DD |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `BASE` | `20 / 30 / 40 / 60` | `48` | `45.83 / 39.58 / 35.42 / 35.42%` | `1.458 / 1.358 / 1.265 / 1.103` | `+26.27 / +20.37 / +14.75 / +4.26%` | `-13.22 / -14.09 / -15.38 / -19.67%` |
| `MIN_HOLD_24H` | `20 / 30 / 40 / 60` | `45` | `46.67 / 42.22 / 40.00 / 40.00%` | **`1.604 / 1.502 / 1.406 / 1.238`** | **`+35.91 / +29.96 / +24.27 / +13.60%`** | `-13.29 / -13.91 / -14.53 / -18.26%` |
| `TRAIL_ARM3.0_DIST2.5_MIN24` | `20 / 30 / 40 / 60` | `45` | **`60.00 / 60.00 / 57.78 / 57.78%`** | **`1.538 / 1.423 / 1.316 / 1.124`** | `+25.34 / +19.84 / +14.59 / +4.74%` | **`-9.84 / -10.44 / -11.88 / -14.68%`** |

*Exploratory historical evidence only — NOT promoted until validated on fresh untouched/prospective shadow data.*

## 3. Immutable Safety Locks & Remaining Blockers

- `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`, `execution_allowed=false`.
- **No public GitHub push.** **No Phase 61.**
- **Readiness Gate:** **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**.
- **Remaining:** `Cryptofeed` (MSVC Build Tools absent), `RD-Agent` (no Ollama/API key & `~3.2 GB` free RAM), `L2` `15m–7d` & `30–500` live virtual trades (`PENDING_REAL_ELAPSED_TIME`), physical mic/speaker & Electron desktop verification (`OPERATOR_VERIFICATION_REQUIRED`).
