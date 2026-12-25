# Forex Market Intelligence Report

**Date:** 2026-12-20 (Sunday)  
**Providers:** `mt5_broker_terminal` (authoritative execution) & `biquote_market_data` (secondary read-only feed)

---

## 1. Dynamic Discovery & Coverage

- **MT5 Broker Terminal (`MetaQuotes-Demo`, `5060453829`):** `13,087` total broker symbols (Sunday market close: `0` tradable in batch).
- **biquote.io (`quotedWithinDays=7`):** **`695`** active instruments discovered (`198` Forex, plus Metals/Indices/Crypto CFDs).
- **Batch Quotes (`GET /api/latest` with repeated `symbols` param):** `100` scanned in `1,358.5ms` (`25` open Sunday non-FX, `75` closed/stale Sunday FX/Metals, `0` failed).

---

## 2. Live Session & Currency Strength (`2026-12-20T10:14:19Z`)

- **Session State:** `WEEKEND_CLOSED` (`Sunday`, `market_closed_weekend: true`, `active_sessions: []`, `active_overlaps: []`).
- **Data Mode:** **`CLOSED_SESSION_LAST_CHANGE`** (explicitly flagged so Friday closing changes are not mistaken for live session momentum).
- **USD Strength:** **`NEUTRAL_USD`** (score `0.109`).
- **Strongest Sampled Currencies:** `AUD (+0.326%)`, `NZD (+0.140%)`, `USD (+0.109%)`.
- **Upcoming Calendar Events Attached (7d Window):** **`40`** events shown in Forex Intelligence payload (`200` total synced in M10).

---

## 3. Data Integrity & Limitations

- **Volume Handling:** OTC FX real volume is always `0`; `volume` is stored as `None` (`volume_type = "UNAVAILABLE"`), `last_price = None`, and `mid` is used as reference price. No fake VWAP is computed on FX tick volume (`vwap: None`, verified by `test_analyze_ohlcv_bars_trending_and_no_fake_vwap_on_fx`).
- **OHLC Rolling Window Caps (from biquote docs):** M1=`300`, M5=`288`, M15/M30=`192`, H1=`168`, H4=`180`, D1=`500` bars (deep FX history remains on MT5 IPC).
- **Central Bank Policy Rate Table:** Not bundled in biquote free quotes; upcoming rate decisions are tracked via the M10 Economic Calendar.
- **No Broker Substitution:** biquote quotes are never used for MT5 order execution.
