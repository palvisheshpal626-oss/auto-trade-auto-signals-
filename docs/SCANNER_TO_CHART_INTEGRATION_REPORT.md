# Scanner-to-Chart Integration Report

**Date:** 2026-12-20  
**Files Changed:** `frontend/src/app/scanner/page.tsx`, `frontend/src/app/charts/page.tsx`, `frontend/src/components/charts/MT5TerminalChart.tsx`, `frontend/src/app/trading/page.tsx`, `frontend/src/lib/types.ts`

---

## 1. Navigation Contract Preserving Provider, Market & Timeframe

- **M02 AG Grid (`/scanner`):**
  - Added explicit `Chart` action column (`Open Chart`) and `onRowClicked` navigation.
  - Passes `/charts?symbol={broker_symbol}&provider={provider}&market={market}&timeframe=M15`.
- **Automated Pattern Scanner Table (`/scanner`):**
  - Updated `Open Chart` link from `/trading` to `/charts?symbol={instrument}&provider={provider}&market={market}&timeframe={timeframe}&loadPatterns=1`.
  - Added Multi-Market Provider Scan Breakdown cards (`CRYPTO_SPOT`, `CRYPTO_FUTURES`, `FOREX_BIQUOTE`, `MT5_BROKER`) displaying separate `Discovered`, `Scanned`, `OK`, `Stale`, `Failed`, `Skipped`, and `last_error`.
  - Added `flex-wrap gap-2` to card headers after browser audit caught `CRYPTO_FUTURES` crowding `binance_futures_public`.
- **`/charts` Hydration & Request Propagation:**
  - Hydrates `?symbol=&provider=&market=&timeframe=&loadPatterns=1` on mount **before** reading `localStorage`, so URL context is never overwritten.
  - `<GlobalMarketSelector onChange={(sym, item) => ...} />` preserves `item.provider`, `item.market_category`, `item.original_symbol`, and `item.execution_available`.
  - Propagates `provider` and `market` to **every** chart call: `chart-data`, `indicators`, `overview`, `tick`, `multi-timeframe`, `smc/overview`, `smc/multi-timeframe`, `support-resistance`, `fibonacci`, `candlestick-patterns`, `chart-patterns`, `order-flow/overview`, `scanner/patterns/{symbol}`, and `snapshot`.
  - Fixed S/R overlay parsing (`sr.support` + `sr.resistance`), Fibonacci parsing (`fb.fibonacci?.retracement_levels`), and Unified Signals endpoint URL (`/api/v1/opportunities/unified-signals?limit=100`).
  - Clears `detectedScannerPatterns` and `activeSignals` at the start of `loadAnalysis` so timeframe switching never displays stale labels.
- **`MT5TerminalChart.tsx` Honest Provenance & States:**
  - Replaced hardcoded `Source: MT5 Terminal (WS: ...)` with real `providerLabel`, `market`, `volumeType`, `Bars`, `chartState`, `liveTransport`, `Last Candle`, `Last Tick`, and `freshnessSeconds`.
  - Supports all 9 explicit states: `LOADING_HISTORICAL_DATA`, `HISTORICAL_DATA_READY`, `LIVE_UPDATING`, `MARKET_CLOSED`, `STALE_DATA`, `PROVIDER_DISCONNECTED`, `NO_HISTORICAL_DATA`, `SYMBOL_UNSUPPORTED`, `API_ERROR`.
  - Guards live ticks with `liveTick.symbol` matching (prevents cross-instrument contamination), `tickKey` deduplication (prevents double-mutation), and `tickAgeSec <= 90` freshness check (prevents weekend `MARKET_CLOSED` charts like `XAUUSD` from flipping to `LIVE_UPDATING` on stale ticks).
  - Fixed volume readout to use `real_volume` when `> 0` instead of `0 ?? real_volume`.
- **`/trading` Consistency:**
  - Passed `provider`, `market`, `volumeType`, `lastCandleTs`, and `symbol` in `liveTick` and `?provider=` in the WS URL so `/trading` stays consistent with `/charts`.

---

## 2. Browser Verification of Scanner -> Chart Navigation

Performed by `browser` subagent on `http://127.0.0.1:3000`:
- Opened `/scanner`, confirmed all 4 Multi-Market Breakdown cards and `Detected: 295` pattern rows rendered.
- Clicked `Open Chart` for `1INCHUSDT · CRYPTO_SPOT (binance_spot_public) · H1 · MORNING_STAR`.
- Navigated directly to `http://127.0.0.1:3000/charts?symbol=1INCHUSDT&provider=binance_spot_public&market=CRYPTO_SPOT&timeframe=H1&loadPatterns=1`.
- Confirmed rendered H1 candlesticks, `Provider: Binance Spot (Public REST/WS)`, `Market: CRYPTO_SPOT`, `DATA_ONLY`, `LIVE UPDATING`, `Bars: 200`, `Fresh: 0s`, `Detected Scanner Patterns (6)`, `RSI(14): 45.9`, Fib/OB/FVG/Liq/Resistance overlays.
- Host-verified screenshot: `C:/Users/palvi/.gemini/antigravity/brain/7a12617c-3b8e-412f-9f55-9a9d958bdbd6/browser_evidence/cfa680f0-bed9-47b4-8885-37427e4c243f/final_step_17.png`.
