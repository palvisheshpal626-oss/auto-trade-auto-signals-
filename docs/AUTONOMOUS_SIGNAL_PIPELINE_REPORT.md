# Autonomous Signal Pipeline Report

**Date:** 2026-12-20  
**Files Modified:** `backend/app/core/container.py`, `backend/app/autonomous/controller.py`, `backend/app/voice/intelligence.py`

---

## 1. Unified Pipeline Wiring

```
Authoritative Registry (16,009 instruments)
  → Multi-Provider Candles & Ticks (MT5 / Binance Spot / Futures / biquote)
  → Multi-Timeframe Analysis + Pattern Scanner (278 detections)
  → UnifiedSignalLifecycleEngine (8 deduplicated signals, 24 transitions)
  → Best Trade Opportunity (/opportunities) & AutonomousMasterController
  → M18 Independent Risk Firewall (25 rules, mandatory)
  → M19 MT5_DEMO Execution (allow_live_execution = false; DATA_ONLY blocked)
  → MT5AccountSync (27/27 deals preserved)
```

---

## 2. Live Verification (`2026-12-20T10:32Z`)

- `GET /api/v1/autonomous/status`:
  - `state`: **`STOPPED`** (`effective_state: STOPPED`)
  - `market_intelligence.unified_signals_total`: **`8`**
  - `market_intelligence.unified_signals_demo_approved`: **`0`**
  - `market_intelligence.pattern_stats.patterns_detected`: **`278`**
- **Instrument-Specific Execution Guard:**
  - `trading/page.tsx` `submitOrder()` blocks any symbol where `!isExecutionEnabled` (`DATA_ONLY`).
  - `MarketRegistryService.filter_items(..., executable_only=True)` returns **`0`** for external Crypto (`ALL_CRYPTO`), ensuring no Binance symbol can be sent to MT5.
- **Historical Data Intact:** `mt5_synced_deals: 27`, `m19_trades: 16`.
- **M18/M19 Regression Tests:** `test_m18_risk_engine.py` and `test_m19_execution.py` **PASSED** (`task-10488`).
- **MOTI Explanation Verified:** `"Why has autonomous trading not executed a trade?"` accurately cites `STOPPED`, `0 of 8 unified signals passed DEMO approval`, `calibrated probability UNAVAILABLE`, and mandatory `M18/M19` (`MT5_LIVE` disabled).
