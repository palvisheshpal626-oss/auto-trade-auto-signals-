# Pattern Scanner Verification Report

**Date:** 2026-12-20  
**API Endpoints:** `GET /api/v1/scanner/patterns`, `POST /api/v1/scanner/patterns/scan`, `GET /api/v1/scanner/patterns/{symbol}`  
**UI:** `frontend/src/app/scanner/page.tsx` (integrated Pattern Scanner panel with filters + deep-link `Open Chart` button)

---

## 1. Live Scan Output (`2026-12-20T10:32Z`)

- `total_supported`: `16,003`
- `instruments_scanned`: `10` (Crypto Spot, Crypto Futures, biquote Forex, MT5 `XAUUSD` across `M15`, `H1`, `H4`)
- `instruments_waiting`: `15,993`
- `stale_instruments`: `4` (`EURUSD`, `GBPUSD`, `USDJPY`, `XAUUSD` on Sunday close)
- `patterns_detected`: `278` (`265` unique in SQLite `mm_detected_patterns`)
- `bullish_patterns`: `124` | `bearish_patterns`: `111`
- `confirmed_patterns`: `105` | `unconfirmed_patterns`: `171` | `invalidated_patterns`: `2`

---

## 2. Live Filter & Deep-Link Checks

- **Bullish filter (via MOTI & query):** `124` bullish (`ETHUSDT H1 MORNING_STAR CONFIRMED`, `BTCUSDT H1 THREE_WHITE_SOLDIERS CONFIRMED`).
- **Bearish filter:** `111` bearish (`BNBUSDT H1 EVENING_STAR CONFIRMED`, `BTCUSDT M15 BEARISH_ENGULFING CONFIRMED`).
- **Confirmed Breakout filter:** `0` (accurately returned none).
- **Forex Reversal filter:** `27` (`EURUSD`/`GBPUSD` `DOUBLE_TOP`/`TRIPLE_TOP` — ALL properly marked **`UNCONFIRMED`** because FX is closed!).
- **Chart deep-link:** Clicking `Open Chart` navigates to `/trading?symbol=...&provider=...&market=...&timeframe=...&loadPatterns=1`, automatically opening the resolved chart provider and rendering pattern overlay price lines.
- **UI Build:** `/scanner` compiled cleanly (`389 kB`, HTTP `200`).
