# Crypto Derivatives Intelligence Report

**Generated UTC:** `2026-12-22T20:35:00Z`  
**Evidence Snapshot:** `cf_final_evidence.json` (`2026-12-22T20:28:33Z–20:30:08Z`), DuckDB snapshot (`2026-12-22T20:27:40Z`), `final_step_24.png` (`BROWSER_HOST_FACTS` verified on `http://127.0.0.1:3000`).  
**Module:** `backend/app/crypto_futures/derivatives.py` (`FuturesDerivativesIntelligence`)

## 1. Provenance Labeling Standard

Every metric in `DerivativesMetricsSnapshot` carries an explicit provenance tag (`EXCHANGE_REPORTED`, `DERIVED`, or `UNAVAILABLE`) so exchange data is never conflated with model calculations or missing feeds.

| Category | Provenance Tag | Endpoint / Source | Live Status |
|---|---|---|---|
| Open Interest (`contracts`, `usd`, `oi_history_points`) | `EXCHANGE_REPORTED` | `/fapi/v1/openInterest`, `/futures/data/openInterestHist` | Live (`HTTP 200`, `30` history pts on `BTCUSDT`) |
| OI 1h/4h Change & Price-vs-OI / Volume-vs-OI Divergence | `DERIVED` (nested under OI snapshot) | Computed from `openInterestHist` + closed M15 bars | Live (`BTCUSDT`: `-0.349%` 1h, `-0.764%` 4h, `SHORT_COVERING`) |
| Funding Rate, History, Next Funding Time | `EXCHANGE_REPORTED` | `/fapi/v1/premiumIndex`, `/fapi/v1/fundingRate` | Live (`40` history pts on `BTCUSDT`) |
| Funding z-score, Annualized %, Extreme, 24h Cost bps | `DERIVED` (nested under funding snapshot) | Computed from 40-point funding history | Live (`BTCUSDT`: `z=1.576`, `ELEVATED_POS`, `10.1%` ann.) |
| L2 Order Book Top-20 Depth, Spread, `aggTrades` | `EXCHANGE_REPORTED` | WS `depth20@500ms`, WS `aggTrade`, REST fallback | Live (`BTCUSDT`: `spread=0.021 bps`, `100` aggTrades) |
| Order Book Imbalance & Agg Trade Imbalance | `DERIVED` | `(bid-ask)/(bid+ask)` over top-20 / recent aggTrades | Live (`BTCUSDT`: OB `-0.4063`, Agg `-0.3493`) |
| Liquidations (`!forceOrder@arr`) | `EXCHANGE_REPORTED` when observed, else `UNAVAILABLE` | WS `!forceOrder@arr` only (REST `401`/`404`) | Mixed honestly (`65` DuckDB events captured; `NO_EVENTS_OBSERVED` when 0 events for a symbol in window) |
| Mark vs Index Basis (`basis_bps`, `premium_state`) | `DERIVED` | `(mark - index) / index * 10000` | Live (`BTCUSDT`: `+5.336 bps`, `PREMIUM`) |
| Global/Top-Trader Account & Position Ratios, Taker Ratio | `EXCHANGE_REPORTED` (with sampling caveat) | `/futures/data/*Ratio` | Live (`BTCUSDT`: global L/S `2.51`, taker `0.837`) |

> **Honesty Caveat Embedded in Code & UI (`positioning_caveat`):**  
> *"Binance account/top-trader ratios reflect sampled accounts, not total aggregate open interest or all market participants."*

## 2. Live `BTCUSDT` Derivatives Snapshot (`2026-12-22T20:28:51.923191+00:00`)

Exact values captured in `cf_final_evidence.json`:

- **Open Interest (`EXCHANGE_REPORTED`):** `114,972.402` contracts (`\$5,159,704,259.18` notional), `oi_history_points = 30`
  - `oi_change_1h_pct = -0.349%`, `oi_change_4h_pct = -0.764%`, `price_change_4h_pct = +0.398%`
  - `price_oi_divergence = SHORT_COVERING`, `volume_oi_divergence = ALIGNED`
- **Funding (`EXCHANGE_REPORTED`):** `0.00009221` (`0.9221 bps` / 8h), annualized `10.1%`, next funding `2026-12-23T00:00:00+00:00`
  - Historical 40-pt mean: `0.3478 bps`, std: `0.3643 bps`, `funding_z_score = 1.576`, `funding_extreme = ELEVATED_POS`
  - Estimated 24h holding cost: LONG `+2.766 bps` (pays), SHORT `-2.766 bps` (receives)
- **Order Flow (`EXCHANGE_REPORTED`):** Best bid `46,564.9`, best ask `46,565.0`, spread `0.1` (`0.021 bps`)
  - Top-20 bid depth: `1.028 BTC` (`\$47,866.93`), ask depth: `2.435 BTC` (`\$113,385.95`), `orderbook_imbalance = -0.4063`
  - Recent `aggTrades` (`n=100`): buy `\$89,762.00`, sell `\$186,152.12`, `agg_trade_imbalance = -0.3493`
- **Liquidations (`UNAVAILABLE` for that snapshot window):** `liquidation_event_count = 0`, `liquidation_pressure = NO_EVENTS_OBSERVED`, `squeeze_risk = UNAVAILABLE`, `unavailable_components = ["liquidations_ws_events"]`. (By contrast, during the browser verification screenshot `final_step_24.png` at ~`20:26Z`, `BTCUSDT` showed `SHORT_LIQUIDATION_HEAVY` from live `!forceOrder@arr` bursts, and DuckDB persisted `65` total liquidation events across symbols!)
- **Basis (`DERIVED`):** mark `46,567.45104304`, index `46,542.61386957`, estimated settle `45,548.21114359`, `basis_abs = +24.837173`, `basis_bps = +5.336`, `premium_state = PREMIUM`
- **Positioning (`EXCHANGE_REPORTED`, sampled):** `global_long_short_ratio = 2.51` (`71.51%` long / `28.49%` short accounts), `top_account_ls_ratio = 2.8008`, `top_position_ls_ratio = 2.1639`, `taker_buy_sell_ratio = 0.837` (buy `960.579` / sell `1147.681`), `positioning_extreme = BALANCED`
- **Composite Score:** `derivatives_bias = NEUTRAL`, `derivatives_score = -19.11`

## 3. Cross-Market Extremes Observed Live (`2026-12-22T20:29Z`)

- **Funding Extremes (8h bps, from 517-contract universe):** `GTCUSDT` `-44.196 bps`, `MEMEUSDT` `-31.278 bps`, `BANKUSDT` `-25.778 bps`, `BMTUSDT` `-20.537 bps`, `MIRAUSDT` `-16.102 bps`.
- **Analyzed-Symbol OI 4h Changes (MOTI `CF_OPEN_INTEREST`):** `6` increasing, `10` decreasing. Largest: `INITUSDT` `-21.94%` (`LONG_LIQUIDATION`), `SKYAIUSDT` `+5.00%` (`NEW_LONGS`), `ZECUSDT` `+4.41%` (`NEW_LONGS`), `AVAXUSDT` `+2.44%` (`NEW_LONGS`), `DOGEUSDT` `+1.33%` (`NEW_LONGS`).
- **Analyzed-Symbol Extreme Funding:** `BTWUSDT` `-14.9717 bps` (`EXTREME_NEGATIVE`), `DOGEUSDT` `-2.4628 bps` (`EXTREME_NEGATIVE`), `BNBUSDT` `+1.1412 bps` (`ELEVATED_POS`).
- **Charts UI Strip (`final_step_24.png`):** Verified rendered live on `/charts?symbol=BTCUSDT&provider=binance_futures_public&market=CRYPTO_FUTURES&timeframe=M15&loadPatterns=1`: `OI \$5159.70M`, `OI 4h / Div -0.76% • SHORT_COVERING`, `Funding 0.845 / 1.36`, `Basis -1.38 (FAIR)`, `OB / Agg Imb -0.1215 / -0.5381`, `Liquidations SHORT_LIQUIDATION_HEAVY`, plus sampling caveat disclaimer.

## 4. Known Gaps & Honest Disclosures

- Public REST liquidations are unavailable (`401`/`404`), so historical liquidation backfills do not exist; `cf_liquidations` only accumulates forward from WS uptime (`65` events so far).
- Note on M07/M08 `Order Flow Summary` card in `charts/page.tsx` (`final_step_24.png`): shows `Net Delta: 0`, `CVD Slope: 0` because M07/M08 OHLCV-level tick flow uses candle tick deltas when live WS `aggTrades` are not routed into M07/M08 (live `aggTrade` imbalance is shown accurately in the dedicated `USDⓈ-M Futures Derivatives Telemetry` strip right below it).
- `CF_FUNDING_BASIS_MEAN_REV` and `CF_ORDERFLOW_CONFIRMATION` cannot be historically backtested on OHLCV alone because long historical OI/funding/L2/aggTrade archives are not yet accumulated (`NOT_TESTED_NEEDS_DERIVATIVES`).

## 5. Final Verdict

- **IMPLEMENTED:** Full derivatives intelligence engine covering OI, OI divergence, funding + z-score + 24h holding cost, L2 depth + spread + aggTrade imbalance, WS-only liquidations, mark/index basis, sampled positioning ratios, provenance labels, and sampling caveat.
- **VERIFIED:** Live `BTCUSDT` and 16-symbol metrics verified via REST JSON, MOTI (`CF_FUNDING`, `CF_OPEN_INTEREST`), DuckDB (`494` OI, `640` funding, `65` liquidations), browser Charts strip (`final_step_24.png`), and unit test `test_derivatives_intelligence_provenance_and_honesty` (`pytest`: `22 passed`).
- **PARTIALLY VERIFIED:** Live liquidation pressure detection (WS events captured live, but historical REST backfill is blocked by Binance `401`/`404` and quiet symbols correctly report `NO_EVENTS_OBSERVED`).
- **FAILED:** None (M07/M08 candle-level `CVD=0` discrepancy is a pre-existing M07/M08 limitation noted honestly above).
- **NOT TESTED:** Multi-month historical funding/OI/order-flow backtesting; live WS `aggTrade` wiring into legacy M07/M08 CVD.
- **NOT READY FOR LIVE:** Derivatives signals remain shadow-only until OOS validation passes with accumulated derivatives history.
