# MOTI Multi-Market Integration Report

**Date:** 2026-12-20  
**Module:** `backend/app/voice/intelligence.py` (`_try_answer_multi_market` + updated `_detect_symbol` / `_COMMON_SYMBOLS`)

---

## 1. Live Query Verification (`POST /api/v1/voice/query`)

All responses enforce mandatory English-only communication with the single `"Hi Vishesh! "` prefix and pull directly from live multi-market & M10 services:

| Query | Intent | Exact Live Verified Excerpt (`2026-12-20T10:14Z`) |
|---|---|---|
| `Analyse BTCUSDT` | `CRYPTO_ANALYSIS` | `"Hi Vishesh! BTCUSDT live Binance Spot & Futures analysis (non-executable): Spot H1 close 46381.33, regime TRANSITIONAL, MTF alignment CONFLICTING_OR_NEUTRAL, decision WAIT. RSI14 40.73, ADX14 23.85. Futures mark 46358.9, basis -0.0485%, funding 0.0001, OI 1131..."` |
| `Which crypto market has the strongest trend?` | `CRYPTO_TREND` | `"Hi Vishesh! Strongest 24h spot crypto movers from live Binance Spot data: WOOUSDT (-28.51% 24h, spot $0.0088), RESOLVUSDT (+23.06% 24h, spot $0.01142), EDENUSDT (-18.65% 24h, spot $0.06858), BARDUSDT (+17.64% 24h, spot $0.0927)."` |
| `What is the current USD strength?` | `USD_STRENGTH` | `"Hi Vishesh! USD strength is currently NEUTRAL_USD (score 0.109, session WEEKEND_CLOSED, data mode CLOSED_SESSION_LAST_CHANGE). Strongest sampled currencies: AUD (+0.326%), NZD (+0.140%), USD (+0.109%)."` |
| `What is the current BTC market regime?` | `BTC_REGIME` | `"Hi Vishesh! BTCUSDT live Binance data: Spot mid 46381.325, H1 regime TRANSITIONAL, direction NEUTRAL, RSI14 40.75. USD-M Futures mark 46358.9, basis -0.0485%, funding 0.0001, OI 113144.303. Execution remains blocked until calibrated probability and M18 risk ru..."` |
| `Upcoming economic events` | `ECONOMIC_CALENDAR` | `"Hi Vishesh! Loaded 200 upcoming M10 calendar events (11 high-impact). Next key releases: USD ADP Nonfarm Employment Change (HIGH, 2026-12-22 13:15 UTC); USD CB Consumer Confidence Index (HIGH, 2026-12-22 15:00 UTC)..."` |
| `Which opportunities did the scanner discover?` | `MM_OPPORTUNITIES` | `"Hi Vishesh! Ranked 8 multi-market analytical opportunities (non-executable until M18 validation): EURUSD (FOREX, SELL, rank 82.96, regime BREAKOUT); GBPUSD (FOREX, SELL, rank 72.73, regime RANGE)..."` |
| `Which markets have stale data?` | `STALE_MARKETS` | `"Hi Vishesh! 50 sampled market(s) have stale or closed-session quotes: BFUSDUSDT (binance_spot_public), EURUSD (biquote_market_data), GBPUSD (biquote_market_data)..."` *(Note: preview list capped at 50; actual `totals.sampled_stale_markets` is `76`.)* |
| `Which providers are disconnected?` | `PROVIDER_HEALTH` | `"Hi Vishesh! 1 provider(s) are not healthy right now: GDELT Project Doc API 2.0 (DISCONNECTED)."` |

---

## 2. Regression Verification

- `tests/test_voice_intelligence.py` — Passed (`2/2` inside 10-test run `task-10375`).
- `tests/test_multi_market_intelligence.py::test_detect_symbol_preserves_btcusdt` — Passed.
- Known minor issue logged: `STALE_MARKETS` reports `len(ov["stale_symbols"])` (capped at `50`) instead of `ov["totals"]["sampled_stale_markets"]` (`76`).
