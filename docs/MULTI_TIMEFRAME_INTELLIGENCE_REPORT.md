# Multi-Timeframe Intelligence Report

**Date:** 2026-12-20  
**Module:** `backend/app/data_intelligence/multi_market.py` (`analyze_ohlcv_bars`, `analyze_symbol_mtf`)

---

## 1. Architecture & Timeframes

- Evaluates `M15`, `H1`, `H4`, `D1` (plus `M5`/`M30`/`W1` where supported) strictly from real provider candles — never relabels one timeframe as another.
- Calculates EMA20/50/200, SMA20/50, RSI14, MACD(12,26,9), ATR14, ADX14, Stochastic(14,3), Bollinger Bands(20,2), VWAP (**strictly `None` unless `volume_type` starts with `EXCHANGE_`**), volume spike ratio, market structure (HH/HL/LH/LL), S/R pivots, premium/discount zone, SMC (`BOS`/`CHoCH`, sweeps, EQH/EQL, FVG, OB), and market regime.
- Classifies multi-timeframe alignment transparently as `BULLISH_ALIGNED`, `BEARISH_ALIGNED`, `CONFLICTING_OR_NEUTRAL`, or `INSUFFICIENT_DATA`.

---

## 2. Live Verification (`2026-12-20`)

- `BTCUSDT` (`binance_spot_public`): `H1` close `46376.79` (`TRANSITIONAL`, `CONFLICTING_OR_NEUTRAL`, decision `WAIT`, rank `39.45`).
- `EURUSD` (`biquote_market_data`): Weekend closed (`MARKET_CLOSED`), last-session analysis flagged with `stale_data = True` and downgraded pattern confirmations (`UNCONFIRMED`).
- `XAUUSD` (`mt5_broker_terminal`): `120` `H1` bars loaded; `VOL_EXPANSION_BREAKOUT` remains restricted strictly to its frozen `XAUUSD H1` research scope.
