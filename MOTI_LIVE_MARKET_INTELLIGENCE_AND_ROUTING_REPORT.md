# MOTI Live Market Intelligence & Universal Routing Report

**Date:** 2026-12-20  
**Project:** `E:\AI tool for tr`  
**Component:** `backend/app/voice/intelligence.py`

---

## 1. Root Causes & Implemented Fixes

1. **Silent `EURUSD` Substitution & Unsupported Symbol Handling:**
   - Previously, `handle_query()` fell back to `"EURUSD"` when `_detect_symbol()` returned `None`.
   - Added `_get_known_broker_symbols()` and `_extract_unknown_symbol_candidate()` using `difflib.get_close_matches()`. Misspelled symbols (e.g. `EROUSD`) prompt for clarification (`"Did you mean EURUSD?"` with `ctx["suggested_symbol"]`), and unsupported symbols (e.g. `XYZ123`) return `SYMBOL_UNSUPPORTED` without substituting another symbol.

2. **Live Broker Quotes, Spread, Freshness & Scan Offer (`_answer_live_quote`):**
   - Retrieves `mt5.symbol_info(symbol)` and `mt5.symbol_info_tick(symbol)`.
   - Reports exact `bid`, `ask`, `mid`, `spread` (points & price), and UTC tick timestamp.
   - Checks tick age: if `age_sec > 300`, explicitly warns that the market appears closed / quote is historical (`stale: true`) and never claims the market is actively moving. When fresh, offers to scan the symbol (`ctx["pending_scan_symbol"]`) and runs `_answer_symbol_analysis(..., is_scan=True)` if Vishesh agrees (never placing a trade).

3. **Real Candle Timestamps & Indicator Values (`_answer_symbol_analysis`):**
   - Reports actual analysed historical M15 candle count, latest bar UTC timestamp, computed indicators (`RSI_14`, `EMA_21`, `ATR_14`), bias, regime, and live broker `bid`/`ask` when connected. Explicitly returns `ANALYSIS_UNAVAILABLE` if fewer than 30 bars exist.

4. **Scanner, Signal Pipeline & Open Positions Routing (`_answer_scanner_status`, `_answer_signal_pipeline`, `_answer_positions`):**
   - Added live handlers for `"Why is the scanner stopped?"`, `"How many markets are being scanned?"`, `"How many signals were generated?"`, `"Did my last trade execute?"`, and `"How many trades are open?"` (`trades?\s*(?:are\s+)?open|how\s+many\s+trades`).
   - Clearly distinguishes generated signals, Hunter PASS candidates, rejections, M19 execution attempts, open positions, and closed trades.

5. **Clean Contextual Follow-Up & Mandatory `"Hi Vishesh!"` English Output:**
   - Unified `CONTEXTUAL_FOLLOW_UP` handling, removed the `"I'm here and ready to help! What would you like to discuss?"` catch-all, and enforced `"Hi Vishesh! "` once on both transcript (`answer`) and TTS (`speak_text`).

---

## 2. Modified Files

- `backend/app/voice/intelligence.py`
- `backend/tests/test_moti_natural_conversation.py`

---

## 3. Verification Results

- **Backend Voice Pytest Suites (`tests/test_voice_tts_queue.py`, `tests/test_moti_voice_assistant.py`, `tests/test_moti_natural_conversation.py`, `tests/test_voice_intelligence.py`):**
  - **16 passed, 1 warning in 22.28s** (zero failures, zero skipped).
- **Live `/api/v1/voice/query` (`http://127.0.0.1:8000`):**
  - `What is EURUSD price?` -> `LIVE_QUOTE`: `"Hi Vishesh! The market appears closed or no fresh tick has arrived for EURUSD. The last recorded quote at 2026-12-18 23:59:50 UTC (102425s ago) shows bid 1.06663, ask 1.06666, and spread 3 points (0.00003)."` (correctly detected weekend/stale market).
  - `Analyse XAUUSD.` -> `ANALYSIS`: `"Hi Vishesh! XAUUSD M15 analysis: Analysed 120 historical M15 candles up to 2026-12-18 22:45:00+00:00. Overall bias is NEUTRAL (regime: UNKNOWN). Live broker bid 3647.33, ask 3647.56."`
  - `What is EROUSD price?` -> `SYMBOL_CLARIFICATION`: `"Hi Vishesh! Symbol 'EROUSD' was not found on the connected broker. Did you mean EURUSD?"`
  - `Analyse XYZ123` -> `SYMBOL_UNSUPPORTED`: `"Hi Vishesh! Symbol 'XYZ123' is not available or supported on the connected broker."`
  - `Why is the scanner stopped?` -> `SCANNER_STATUS`: `"Hi Vishesh! Market scanner is in Batch 3 with 930/13087 unique instruments scanned (Autonomous state: STOPPED, reason: Autonomous mode is STOPPED by user or awaiting START). Latest opportunity scan checked 350 candidates with 0 eligible setup(s)."`
  - `What is the current account equity?` -> `PNL`: `"Hi Vishesh! MT5 DEMO P&L (VERIFIED): Floating P&L is $0.00. Last 24h realized net P&L across 0 closed trades is $0.00. Balance $96033.43, Equity $96033.43."`
  - `How many signals were generated?` -> `SIGNAL_PIPELINE`: `"Hi Vishesh! Signal pipeline summary: 0 signals generated, 0 Hunter PASS candidates, 0 rejected, 28 M19 execution attempt(s), 0 open position(s), and 13 closed trade(s). Last M19 order attempt: EURUSD BUY status FILLED."`
  - `What is AI?`, `What is Python?`, `What is RSI?`, `Explain it with an example` -> all returned accurate `"Hi Vishesh! ..."` answers.
- **Limitation:** Live `What is EURUSD price?` was tested on Sunday (2026-12-20), when forex markets are closed, so the broker tick was `102,425s` old and MOTI accurately reported the stale/market-closed state rather than claiming live movement. Fresh-tick `pending_scan_symbol` flow was verified in `test_moti_live_quote_unsupported_symbol_stale_and_scanner`.
