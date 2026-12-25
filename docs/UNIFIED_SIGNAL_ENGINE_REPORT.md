# Unified Signal Engine Report

**Date:** 2026-12-20  
**Module Added:** `backend/app/opportunities/signal_engine.py` (`UnifiedSignalLifecycleEngine`)  
**API Endpoints:** `GET /api/v1/opportunities/unified-signals`, `POST /api/v1/opportunities/unified-signals/generate`, `GET /api/v1/opportunities/unified-signals/{signal_id}/lifecycle`  
**SQLite Tables:** `mm_unified_signals`, `mm_signal_transitions`

---

## 1. Architecture & Lifecycle States

Implements the full 11-state lifecycle (`DETECTED`, `ANALYSING`, `VALIDATED`, `WAITING_FOR_CONFIRMATION`, `APPROVED`, `REJECTED`, `EXPIRED`, `INVALIDATED`, `EXECUTION_PENDING`, `EXECUTED`, `CLOSED`) with timestamped transition reasons persisted to SQLite.

Integrates:
- Multi-Market MTF analysis (regime, indicators, structure, SMC, volume).
- `MultiMarketPatternScanner` matched detections & chart `overlay_lines`.
- `NewsMacroEngine` (M10 economic calendar lockouts).
- Strategy scope checks (`VOL_EXPANSION_BREAKOUT` restricted to `XAUUSD H1`; legacy suspended strategies stay inactive).
- Cost estimate (`0.08R` crypto, `0.12R` FX reference) and strict `calibrated_probability: None` (never fabricated!).
- Venue execution boundary: external feeds (`binance_spot_public`, `binance_futures_public`, `biquote_market_data`) are permanently `DATA_ONLY` (`execution_eligible: false`).

---

## 2. Live Verification & Deduplication (`2026-12-20T10:32Z`)

- Startup auto-populated **`8`** unified signals and **`24`** lifecycle transitions (`mm_unified_signals: 8`, `mm_signal_transitions: 24`).
- **Two consecutive live calls to `POST /api/v1/opportunities/unified-signals/generate`:**
  - Call 1: `generated=0, dedup=8, total=8, approved=0`
  - Call 2: `generated=0, dedup=8, total=8`
- **Sample Lifecycle Trace:** `EURUSD` (`REJECTED`) → `['DETECTED', 'ANALYSING', 'REJECTED']`.
- **Unit Test (`test_unified_signal_dedup_and_expiration`):** **PASSED** — verified dedup, `DATA_ONLY` execution blocking, transition history, and TTL expiration (`WAITING_FOR_CONFIRMATION` → `EXPIRED`).
