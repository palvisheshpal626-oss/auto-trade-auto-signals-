# Global Signal UI/UX Redesign Report

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance` | **Baseline:** `c138906`
**Build ID:** **`9XKSBTU8l3Dby6sNlSt2M`** (`tsc --noEmit` `RC=0`, `next build` `RC=0`, `28/28` routes in `6.4s`)

## What Was Redesigned

- **`frontend/src/components/CryptoFuturesOpportunityCard.tsx`:** Completely rebuilt from a dense 4-panel `font-mono text-[11px]` debugging console into a clean, **3-second-readable institutional trading signal card**:
  - **Row 1 (Hero):** `22px` bold instrument name, timeframe pill, large **`BUY` (`#00E5A0`) / `SELL` (`#FF476F`) / `WAIT` (`#FFB020`)** decision badge with arrow icon (rejected LONG/SHORT candidates **never** show as BUY/SELL), `24px` tabular Market Price, and `Chart` link.
  - **Row 2 (4 Essential Tiles):** **Entry** (or Entry Zone), **Stop Loss** (`#FF476F`), **Take Profit (1 / 2)** (`#00E5A0`), and **Net Reward : Risk** (`1 : X.XX`, green if `>= 1.80`, amber if below).
  - **Row 3 (Plain-English AI Summary):** Concise human-readable reason (e.g. `"Market outlook: Bullish. Wait — Strategy has not passed independent validation."`) + honest **`Win probability: Not available`** pill (only shows `%` when `calibration_status === "CALIBRATED_POSITIVE_SKILL"`).
  - **Row 4 (Collapsed by Default):** **`View Full AI Analysis`** toggle preserves **100%** of backend metadata (Signal ID, strategy version, validation, lifecycle, outcome, mark/bid/ask/spread, freshness, fees/slippage/funding, expected net value, regime, MTF alignment, ranking score, calibration raw status, meta-label, full rejection reasons).

## Verified Status & Remaining Items

- Backend root causes remain documented in [ADVANCED_SIGNAL_ENGINE_FORENSIC_AUDIT.md](ADVANCED_SIGNAL_ENGINE_FORENSIC_AUDIT.md) (`ws_max_symbols=12`, `max_symbols=10`, `CF_MTF_CONFLUENCE tp1_r=1.6`, `cf-platt-cal-v1.0.0` sample-only label).
- Interactive screenshots (`1366×768` / `1920×1080`), Electron installer rebuild, and physical mic/speaker checks remain **`OPERATOR_VERIFICATION_REQUIRED`**.
- **Safety locks preserved:** `shadow_mode=true`, `live_trading_enabled=false`, `real_trading_authorized=false`, `auto_promotion_applied=false`, `adapter_capability=DATA_ONLY`, `min_reward_risk=1.80`, `execution_allowed=false` | **No public GitHub push** | **No Phase 61** | **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`MANUAL_SIGNAL_NOT_READY`** | **`WAIT`**.
