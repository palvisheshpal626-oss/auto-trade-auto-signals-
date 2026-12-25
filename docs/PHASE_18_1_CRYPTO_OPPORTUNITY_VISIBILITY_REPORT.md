# PHASE 18.1 — CRYPTO FUTURES SIGNAL INTEGRATION & BEST TRADE OPPORTUNITY REPAIR

- **Date:** 2026-12-23
- **Project:** `E:\AI tool for tr`
- **Primary Market:** Binance USDⓈ-M USDT Perpetual Futures (`binance_futures_public` / `BINANCE_FUTURES`)
- **Mode & Execution Lock:** `shadow_mode = true` | `live_trading_enabled = false` | `real_trading_authorized = false` | `adapter_capability = DATA_ONLY`
- **Scope Boundary:** Phase 18.1 **only** (no Phase 18.2+ tasks, no full Fincept integration, no strategy edits, no lowered thresholds, no DEMO/LIVE orders placed).

---

## Status Summary (Items 1–22)

| # | Requirement | Status | Summary |
|---|---|---|---|
| 1 | Exact root cause | `VERIFIED` | Hardcoded MT5-only `GlobalOpportunityEngine` + unconditional `best = eligible_list[0]` promotion + missing `market` filter + UI lacked `CRYPTO FUTURES` selector & sections A–F |
| 2 | Initial project state | `VERIFIED` | Pre-edit live baseline captured from FastAPI + read-only SQLite |
| 3 | Initial Crypto signal counts | `VERIFIED` | `cf_signals = 166`, `cf_scan_cycles = 22`, `cf_symbol_analyses = 16`, `cf_strategy_validations = 50` |
| 4 | Initial opportunity counts | `VERIFIED` | `/api/v1/opportunities/latest` returned `12` MT5-only rows (`FOREX`, `OTHER`), `0` Crypto Futures |
| 5 | Files inspected | `VERIFIED` | Listed in Section 5 |
| 6 | Files modified | `VERIFIED` | Listed in Section 6 |
| 7 | New files | `VERIFIED` | `crypto_futures_adapter.py`, `CryptoFuturesOpportunityCard.tsx`, `test_phase18_1_crypto_opportunities.py`, this report |
| 8 | Backend implementation | `VERIFIED` | Single read-through adapter from `cf_*` tables; zero duplicate signal records |
| 9 | Frontend implementation | `VERIFIED` | Market selector (`CRYPTO FUTURES` default), shared §6 card, sections A–F on `/crypto-futures` Tab 3 |
| 10 | Market-filtering implementation | `VERIFIED` | Backend + frontend filtering (`CRYPTO_FUTURES`, `FOREX_MT5`, `ALL`), zero cross-market fallback or unit mixing |
| 11 | Qualification logic changes | `VERIFIED` | Shared strict gates for Crypto Futures and Forex/MT5; zero non-qualified candidates promoted to `best_opportunity` |
| 12 | Real-time update behaviour | `VERIFIED` | 10s polling with `AbortController` + immediate state clear on switch; `Last Update:` advanced `06:19:47 -> 06:19:57 UTC` |
| 13 | Actual database records | `VERIFIED` | `cf_signals = 191` reconciled identically with API (`PARITY: True`), `0` duplicates on repeated API reads |
| 14 | Actual API responses | `VERIFIED` | Live responses captured for `CRYPTO_FUTURES`, `FOREX_MT5`, `ALL`, and `/crypto-futures/opportunity-view` |
| 15 | Three live scan-cycle results | `VERIFIED` | Cycles `cf-3f3b7a1406`, `cf-6198a7d19a`, `cf-0a9deb9f17`: each `10/10` OK, `0` failed, `WS_LIVE`, `error=null` |
| 16 | Backend test results | `VERIFIED` | Full suite `40 passed, 0 failed` (1 pre-existing numpy warning); post-polish opportunity suite `16 passed, 0 failed` |
| 17 | TypeScript check results | `VERIFIED` | `npx tsc --noEmit` exited `0` (after fixing 1 null check on `best.mtf_alignment?.join`) |
| 18 | Production build results | `VERIFIED` | `npm run build` exited `0` (`27/27` routes prerendered cleanly) |
| 19 | Browser verification | `PARTIALLY_VERIFIED` | Tests A, B, C, D, E, G, H, I **PASS**; Test F loading state verified, live API fault injection **not** run in browser (covered by unit test `test_18`) |
| 20 | Existing Forex regression results | `VERIFIED` | `test_opportunities.py`, `test_opportunity_hunter.py`, `test_pnl_reset_and_hunter_threshold.py` pass; Forex/MT5 UI tab intact |
| 21 | Execution safety verification | `VERIFIED` | `mt5_synced_deals=27`, `m19_trades=16`, `exch_orders=0`; Crypto-to-MT5 returns HTTP `403`; UI buttons disabled (`DATA_ONLY`) |
| 22 | Remaining technical blockers | `IMPLEMENTED` | Listed honestly in Section 22 |

---

## 1. Exact Root Cause

Tracing the pipeline (`Binance Futures Market Data -> Market Scanner -> TA -> Strategy -> Signal Generation -> Validation -> Persistence -> Opportunity Ranking -> Backend API -> Frontend Dashboard`) established four concrete defects:

1. **Hardcoded MT5-only pipeline (`backend/app/opportunities/engine.py`)**: `_scan_all_markets_locked()` read only `self.services.scanner.query_snapshots()` and `_compute_sl_tp_and_size()` called `self.services.execution.mt5.symbol_info()` directly. Even though `CryptoFuturesEngine` continuously populated `cf_signals` (`166` rows across `22` cycles), `/api/v1/opportunities/latest` returned `0` Crypto Futures records (`cats: {'OTHER', 'FOREX'}`, `sources: {'MT5 Broker Terminal (MetaQuotes-Demo)'}`).
2. **Unconditional best-opportunity promotion (`backend/app/opportunities/engine.py`)**: Line 958 previously assigned `best = eligible_list[0]` **before** running Hunter/quant gates and regardless of rejection status. On live scan `gscan-2b0157d6`:
   - `best_opportunity` was `AMZZ` (`OTHER`, `BUY`, score `78.54`) despite `hunter_status="HUNTER_ABSTAINED"`, `meta_decision="ABSTAIN"`, `calibrated_probability=null`, `expected_net_value_r=null`, `regime="UNCERTAIN"`, `regime_compatible=false`.
   - `ranked[1]` was `AUDUSD` (`FOREX`, `SELL`, score `77.95`) despite `hunter_status="HUNTER_REJECTED"`, `meta_decision="REJECT"`, `calibrated_probability=0.2088`, `expected_net_value_r=-0.4653`, `regime="UNCERTAIN"`, `regime_compatible=false`.
   - All `12/12` ranked candidates had failed strict qualification gates.
3. **Missing market filtering & MT5 isolation guard (`backend/app/api/opportunity_routes.py`, `signal_engine.py`)**: `GET /api/v1/opportunities/latest` had no `market` filter parameter, never read authoritative `cf_signals`, and `POST /api/v1/opportunities/best/prepare-demo-order` had no guard rejecting `CRYPTO_FUTURES` / `SHADOW` / `DATA_ONLY` candidates before MT5 calls. `signal_engine.py` also lacked `FOREX_MT5` / `MT5` filter handling.
4. **Frontend gaps (`frontend/src/app/opportunities/page.tsx`, `frontend/src/app/crypto-futures/page.tsx`)**: `/opportunities` had no `CRYPTO FUTURES` / `FOREX / MT5` / `ALL MARKETS` selector or Crypto Futures §6 card, and `/crypto-futures` Tab 3 rendered a flat table capped at `limit=100` (clipping older rows) without sections A–F.
5. **Minor pre-existing defects fixed alongside**: 3 `logger.warning(..., top.symbol, exc)` references to undefined `top` in `engine.py` lines 240, 1181, and 1226; `qualification_status` defaulting to `"RESEARCH_CANDIDATE"` on pre-filter rejected MT5 rows (caught by browser Test B and fixed); and `ALL MARKETS` `no_trade_reason` counting the `[:200]` truncated slice instead of total `rejected_count` (caught in evidence JSON and fixed).

---

## 2–4. Initial Project State & Baseline Counts (`2026-12-23T06:00Z`)

- **Safety baseline:** `mt5_synced_deals = 27`, `m19_trades = 16`, `exch_orders = 0`.
- **Initial Crypto Futures DB counts:** `cf_scan_cycles = 22`, `cf_symbol_analyses = 16`, `cf_signals = 166`, `cf_strategy_validations = 50` (`FRAGILE_STRESS: 3`, `INSUFFICIENT_SAMPLE: 29`, `NEGATIVE_EXPECTANCY: 7`, `NOT_TESTED_NEEDS_DERIVATIVES: 10`, `POSITIVE_BUT_INSUFFICIENT_SAMPLE: 1`, `VALIDATED_OOS: 0`).
- **Initial `cf_signals` breakdown:** `WAIT/WAITING_FOR_CONFIRMATION = 75`, `WAIT/EXPIRED = 72`, `SHORT/ACTIVE = 6`, `LONG/TP2_HIT/WIN_TP2 = 5`, `LONG/ACTIVE = 4`, `LONG/SL_HIT/LOSS_SL = 2`, `SHORT/SL_HIT/LOSS_SL = 2`.
- **Initial multi-market tables:** `mm_opportunities = 47`, `mm_unified_signals = 344`.
- **Initial `/api/v1/opportunities/latest` (`gscan-2b0157d6`):** `ranked_count = 12` (MT5-only: `FOREX`, `OTHER`), `0` Crypto Futures.
- **Endpoints probed:** `/api/v1/opportunities/best` and `/api/v1/opportunities` returned `404` (existing route is `/api/v1/opportunities/latest`).

---

## 5. Files Inspected

- `backend/app/opportunities/engine.py`
- `backend/app/opportunities/models.py`
- `backend/app/opportunities/hunter.py`
- `backend/app/opportunities/signal_engine.py`
- `backend/app/api/opportunity_routes.py`
- `backend/app/api/crypto_futures_routes.py`
- `backend/app/crypto_futures/engine.py`
- `backend/app/crypto_futures/signal_store.py`
- `backend/app/crypto_futures/models.py`
- `backend/app/crypto_futures/data_engine.py` (threshold grep: `WS_STALE_SECONDS = 15.0`, `REST_QUOTE_STALE_SECONDS = 30.0`, `spread_bps` penalty scale `20.0–25.0 bps`)
- `backend/app/core/container.py`
- `backend/tests/test_opportunities.py`, `backend/tests/test_opportunity_hunter.py`
- `frontend/src/app/opportunities/page.tsx`
- `frontend/src/app/crypto-futures/page.tsx`
- `frontend/src/app/fund-manager/page.tsx` (lines 700–740)

---

## 6. Files Modified

- [models.py](file:///E:/AI%20tool%20for%20tr/backend/app/opportunities/models.py) — added backward-compatible identity, cost, validation, calibration, and qualification fields to `OpportunityCandidate` and `GlobalScanResult`.
- [engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/opportunities/engine.py) — enforced Hunter + `classify_forex_qualification()` before selecting `best_opportunity`; added `get_market_scan_view()`; stamped MT5 provenance fields; set `qualification_status="REJECTED_CANDIDATE"` on pre-filter rejected rows; fixed undefined `top.symbol` logger bugs; fixed `ALL MARKETS` rejected count in `no_trade_reason`.
- [opportunity_routes.py](file:///E:/AI%20tool%20for%20tr/backend/app/api/opportunity_routes.py) — added `market` and `include_history` query params on `GET /api/v1/opportunities/latest`, added `GET /api/v1/opportunities/crypto-futures`, added HTTP `403` Crypto-to-MT5 execution isolation guard and Hunter-gate-preserving `qualification_status` HTTP `400` guard in `POST /api/v1/opportunities/best/prepare-demo-order`.
- [crypto_futures_routes.py](file:///E:/AI%20tool%20for%20tr/backend/app/api/crypto_futures_routes.py) — added `GET /api/v1/crypto-futures/opportunity-view` using the exact same `build_crypto_futures_opportunity_view()` helper.
- [signal_engine.py](file:///E:/AI%20tool%20for%20tr/backend/app/opportunities/signal_engine.py) — normalized `FOREX_MT5` / `MT5` market filter handling in `list_signals()`.
- [test_opportunities.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_opportunities.py) — added explicit fail-closed assertion (uncalibrated candidate stays in `research_candidates`, `best_opportunity=None`) plus calibrated mock for lifecycle tracking regression.
- [page.tsx](file:///E:/AI%20tool%20for%20tr/frontend/src/app/opportunities/page.tsx) — added primary `CRYPTO FUTURES` (default) / `FOREX / MT5` / `ALL MARKETS` selector with `AbortController` + immediate state clearing, 4 distinct UI states (loading, empty diagnostics, disconnected/unavailable, error with Retry), `CryptoFuturesOpportunityCard` rendering, unit-separated table (`bps` vs `pts`/currency risk), disabled Crypto execution controls, and `10s` polling with `Last Update:` timestamp.
- [page.tsx](file:///E:/AI%20tool%20for%20tr/frontend/src/app/crypto-futures/page.tsx) — upgraded Tab 3 (`Signal Center & Lifecycle`) to sections A–F backed by `/api/v1/crypto-futures/opportunity-view?include_history=true&limit_signals=500`, and raised `/signals` fetch limit from `100` to `300`.

---

## 7. New Files Created

- [crypto_futures_adapter.py](file:///E:/AI%20tool%20for%20tr/backend/app/opportunities/crypto_futures_adapter.py) — authoritative read-through adapter & shared qualification gates (`QualificationStatus`, `normalize_market_filter`, `classify_crypto_futures_qualification`, `classify_forex_qualification`, `build_crypto_futures_opportunity_view`).
- [CryptoFuturesOpportunityCard.tsx](file:///E:/AI%20tool%20for%20tr/frontend/src/components/CryptoFuturesOpportunityCard.tsx) — shared §6 card displaying Market, Signal, Entry/Exit/Costs, Intelligence/Calibration (`WIN PROBABILITY: UNAVAILABLE` + reason), badges (`LONG`/`SHORT`/`WAIT`, `SHADOW`, `DATA_ONLY`, `BINANCE_FUTURES`, `USDⓈ-M USDT PERPETUAL`), and disabled execution button.
- [test_phase18_1_crypto_opportunities.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_phase18_1_crypto_opportunities.py) — isolated `TEST_FIXTURE` suite covering all 22 §15 requirements.
- `docs/PHASE_18_1_CRYPTO_OPPORTUNITY_VISIBILITY_REPORT.md` (this report).

---

## 8–11. Backend, Frontend, Market Filtering & Qualification Logic

- **Zero Schema Change & Zero Duplication:** Reuses existing `cf_signals`, `cf_symbol_analyses`, `cf_strategy_validations`, and `cf_scan_cycles` directly via read-through queries. No duplicate signal records are created for display; original `cfs-...` `signal_id` values are preserved end-to-end.
- **Exact Identity:** Every Crypto Futures opportunity preserves `provider="binance_futures_public"`, `provider_label="BINANCE_FUTURES"`, `market="CRYPTO_FUTURES"`, `exchange="Binance"`, `contract_type="USDⓈ-M USDT PERPETUAL"`, `source_mode="SHADOW"`, `adapter_capability="DATA_ONLY"`, `execution_eligible=false`.
- **Unit Separation:** Crypto Futures cards/rows report `spread_bps` (`spread_points=null`) and `estimated_total_cost_bps`; MT5 rows report `spread_points` and account-currency risk. Never combined.
- **Strict Qualification Enum:** `RESEARCH_CANDIDATE`, `SHADOW_SIGNAL`, `QUALIFIED_OPPORTUNITY`, `REJECTED_CANDIDATE`, `EXPIRED_SIGNAL`, `RESOLVED_SIGNAL`.
- **Thresholds Preserved (never lowered):**
  - Authoritative `min_rr = 1.80` (synced from `AuthoritativeRiskConfig.min_reward_risk`).
  - `min_calibrated_win_probability` read from `hunter_config` (unchanged).
  - `max_spread_bps = 20.0`, `max_quote_age_sec = 30.0`, `max_analysis_age_sec = 360.0`.
  - Calibration floor `30` resolved win/loss signals (currently `9/30`, so `WIN PROBABILITY: UNAVAILABLE`).
- **Live Freshness Honesty:** Reads live quote from `ws.fresh_book_ticker(sym)` -> `data.universe.get(sym)` -> cached analysis (marking actual wall-clock age as `STALE` when older than limits rather than reusing frozen `freshness_seconds`).
- **Opposing-Signal Conflict Check:** Flags any instrument holding simultaneous unresolved `LONG` and `SHORT` signals (`HOMEUSDT`, `BTWUSDT`, `BTCUSDT` caught live).
- **Market Selector Normalization:** `normalize_market_filter()` uses `re.sub(r"[\s/_-]+", "_", ...)` mapping variants of `CRYPTO FUTURES`, `FOREX / MT5`, and `ALL MARKETS` cleanly.

---

## 12. Real-Time Update Behaviour

- `/opportunities` polls `GET /api/v1/opportunities/latest?market=<active>` every `10s` with `AbortController` cancellation on tab switch/unmount, clearing `scan` immediately before switching tabs so previous-market rows never flash.
- `/crypto-futures` polls `/overview`, `/symbols`, `/signals?limit=300`, `/validations`, `/readiness-gates`, `/fincept-research`, and `/opportunity-view?include_history=true&limit_signals=500` every `15s`.
- Verified live in browser Test G: `Last Update:` advanced from `2026-12-23 06:19:47 UTC` to `2026-12-23 06:19:57 UTC` over `12.5s` with `0` console or HTTP `>= 400` errors.

---

## 13–14. Actual Database Records & Live API Responses

Post-verification SQLite snapshot (`E:\AI tool for tr\data\sqlite\trading_system.db`, read-only):

- `mt5_synced_deals`: `27` (unchanged)
- `m19_trades`: `16` (unchanged)
- `exch_orders`: `0` (unchanged)
- `cf_scan_cycles`: `29` (started at `22`; grew via live background + 3 verification cycles)
- `cf_symbol_analyses`: `16`
- `cf_signals`: `191` (`WAIT/WAITING_FOR_CONFIRMATION = 95`, `WAIT/EXPIRED = 72`, `SHORT/ACTIVE = 8`, `LONG/ACTIVE = 7`, `LONG/TP2_HIT/WIN_TP2 = 5`, `LONG/SL_HIT/LOSS_SL = 2`, `SHORT/SL_HIT/LOSS_SL = 2`)
- `cf_signal_transitions`: `683`
- `cf_strategy_validations`: `50` (`0` `VALIDATED_OOS`)
- **Deduplication check:** Repeating `GET /api/v1/opportunities/latest?market=CRYPTO_FUTURES&include_history=true` left `cf_signals = 191` (0 new rows).
- **Endpoint parity:** `GET /api/v1/opportunities/latest?market=CRYPTO_FUTURES` and `GET /api/v1/crypto-futures/opportunity-view` matched identically (`PARITY: True`, `191` total persisted, `15` rejected directional, `0` active long/short shadow, `0` qualified).

Post-polish live API checks (`task-12017`):
- `FOREX_MT5`: `scan_id = gscan-ab734cc9`, `best_opportunity = None`, `rej_returned = 200`, `rej_total = 371`, **`mislabelled = 0`**.
- `CRYPTO_FUTURES`: `best_opportunity = None`, `empty_state_code = SIGNALS_GENERATED_BUT_REJECTED`, `eligible_contracts = 517`, `analyzed_count = 16`, `stale_count = 4`, `wait_count = 95`, `rejected_count = 15`, `expired_count = 72`, `resolved_count = 9`, `qualified_count = 0`, `calibration_display = WIN PROBABILITY: UNAVAILABLE` (`9/30`).
- `ALL`: `best_opportunity = None`, `rejected_count = 386`, `no_trade_reason = "NO QUALIFIED TRADE OPPORTUNITY across ALL MARKETS (0 Crypto shadow, 95 research, 386 rejected)."`.

Why all `15` live directional Crypto Futures signals are currently `REJECTED_CANDIDATE` (honest live evidence):
1. **R:R below authoritative `1.80` minimum** (`15/15` signals had `TP1` R:R of `1.40–1.60 < 1.80`).
2. **Opposing unresolved signals** on 3 instruments: `HOMEUSDT` (`cfs-afa1a7a2f6`/`cfs-72046b2f85` LONG vs `cfs-95bea49f7d` SHORT), `BTWUSDT` (`cfs-9ccef3c195`/`cfs-0cb5567e17` SHORT vs `cfs-c8603b0ce6` LONG), `BTCUSDT` (`cfs-77714b7782`/`cfs-547b033558` LONG vs `cfs-7ddde3deed` SHORT).
3. **Incompatible regime:** `SOLUSDT` `cfs-909fa58a28` (`market_regime = UNCERTAIN`).
4. **Unvalidated strategy:** `15/15` have `strategy_validation_status = NOT_TESTED` (`M15` validations not run; `0/50` `H1` runs passed `VALIDATED_OOS`).
5. **Uncalibrated probability:** `9/30` resolved win/loss shadow outcomes (`WIN PROBABILITY: UNAVAILABLE`).

Sample live card (`cfs-afa1a7a2f6`, `HOMEUSDT`, `LONG`, `M15`, `CF_MTF_CONFLUENCE`): `entry=0.007115`, `sl=0.00674671`, `tp1=0.00770426`, `tp2=0.0081462`, `rr=1.60`, `cost=12.25 bps (0.0237R)`, `spread=1.468 bps`, `freshness=0.3s`, `analysis_age=28.0s`, `score=71.16` (not win probability), `qualification_status=REJECTED_CANDIDATE`, `execution_eligible=false`.

---

## 15. Three Consecutive Live Binance Futures Scan Cycles

| Cycle # | Cycle ID | Start UTC | End UTC | Eligible | Selected | OK / Fail | WS | Created / Dedup / Resolved | API L/S/W/Rej/Qual | Error | DB |
|---|---|---|---|---:|---:|---|---|---|---|---|---|
| 1 | `cf-3f3b7a1406` | `06:16:46.448Z` | `06:17:23.039Z` | 517 | 10 | `10 / 0` | `WS_LIVE` | `2 / 16 / 0` | `0 / 0 / 94 / 15 / 0` | `null` | Persisted |
| 2 | `cf-6198a7d19a` | `06:17:26.222Z` | `06:17:57.428Z` | 517 | 10 | `10 / 0` | `WS_LIVE` | `0 / 18 / 0` | `0 / 0 / 94 / 15 / 0` | `null` | Persisted |
| 3 | `cf-0a9deb9f17` | `06:18:00.572Z` | `06:18:51.023Z` | 517 | 10 | `10 / 0` | `WS_LIVE` | `1 / 17 / 0` | `0 / 0 / 95 / 15 / 0` | `null` | Persisted |

Note: Each cycle selected the top `10` contracts by liquidity score (NOT all `517` eligible contracts). Cycles `cf-3f3b7a1406` scanned `DOGEUSDT`, `cf-6198a7d19a` rotated `SKYAIUSDT`, and `cf-0a9deb9f17` rotated `INITUSDT`. No signals were forced.

---

## 16–18. Automated Tests, TypeScript & Production Build

- **Full Phase 18.1 + Regression `pytest`** (`test_phase18_1_crypto_opportunities.py`, `test_opportunities.py`, `test_opportunity_hunter.py`, `test_cf_performance_calibration_fincept.py`, `test_crypto_futures_engine.py`, `test_exchange_execution_architecture.py`, `test_phase17_multi_provider_scanner.py`, `test_pnl_reset_and_hunter_threshold.py`): **`40 passed, 0 failed, 1 warning`** in `11.29s` (warning: pre-existing numpy `divide by zero` in `chart_ta/indicators.py:334`).
- **Post-polish Opportunity Suites** (`test_phase18_1_crypto_opportunities.py`, `test_opportunities.py`, `test_opportunity_hunter.py`): **`16 passed, 0 failed`** in `9.18s`.
- **All 22 §15 tests** verified in `test_phase18_1_crypto_opportunities.py` (isolated `TEST_FIXTURE` tmp SQLite; live DB untouched) + existing regression files.
- **TypeScript (`npx tsc --noEmit`):** Initial check caught 1 error (`TS18048` on `best.mtf_alignment` line 1173 of `opportunities/page.tsx`); fixed with optional chaining `?.join(" + ")`; re-run exited **`0`**.
- **Production Build (`npm run build`):** Next.js `15.5.29` compiled & prerendered **`27/27` routes**, exited **`0`** (`/opportunities` `14.9 kB`, `/crypto-futures` `9.92 kB`).

---

## 19. Browser Verification (`http://127.0.0.1:3000`, `BROWSER_HOST_FACTS` Confirmed)

Host-verified origin: `http://127.0.0.1:3000` (blocked origins: `none`). Zero console errors and zero HTTP `>= 400` responses across all steps.

- **TEST A (`CRYPTO FUTURES` default) — PASS:** Default tab active with `BINANCE_FUTURES • USDⓈ-M USDT PERPETUAL • SHADOW • DATA_ONLY`; zero Forex symbols; `NO QUALIFIED CRYPTO FUTURES OPPORTUNITY` (`SIGNALS_GENERATED_BUT_REJECTED`); counts matched API (`517/16`, `Qualified 0`, `Shadow/Research 0/95`, `Rejected 15`, `Resolved/Expired 9/72`, `Stale 4`, `WIN PROBABILITY: UNAVAILABLE (9/30)`).
- **TEST B (`FOREX / MT5`) — PASS:** Crypto rows cleared immediately during switch; loaded `gscan-153c3f11` (`16003/382`, `Qualified 0`, `Rejected 382`); `BEST FOREX / MT5 TRADE OPPORTUNITY` displayed `NO QUALIFIED FOREX / MT5 OPPORTUNITY`. (Minor pre-filter label mismatch surfaced here and fixed in backend `engine.py`, verified live `mislabelled: 0`.)
- **TEST C (`ALL MARKETS`) — PASS:** Loaded `gscan-153c3f11+cf-0a9deb9f17` (`16520/398`, `Qualified 0`, `Rejected 397`); `BINANCE_FUTURES` (`bps`) and `MT5` (pts/risk) stayed clearly separated; rejected items excluded from `QUALIFIED`.
- **TEST D (No rejected promotion) — PASS:** `0` rejected items appeared as `QUALIFIED` across all 3 tabs.
- **TEST E (No Forex fallback) — PASS:** `0` Forex symbols on `CRYPTO FUTURES`.
- **TEST F (Loading & error states) — PARTIALLY_VERIFIED:** Explicit clearing/loading banner verified live during tab switch; live backend error fault-injection was **not** performed in the browser (error-handling branch covered in unit test `test_18`).
- **TEST G (Live updates) — PASS:** `Last Update:` advanced `06:19:47 UTC -> 06:19:57 UTC` over `12.5s`.
- **TEST H (Reload consistency) — PASS:** Page reload persisted `CRYPTO FUTURES` default tab, `cf-0a9deb9f17`, and exact counts.
- **TEST I (Execution disabled) — PASS:** All Crypto Futures items tagged `DATA_ONLY` with zero enabled execution controls.
- **`/crypto-futures` Tab 3 (`Signal Center & Lifecycle`) — PASS:** All 6 sections A–F verified live matching `/opportunities`: `A` (`NO QUALIFIED CRYPTO FUTURES OPPORTUNITY`), `B` (`0`), `C` (`0`), `D` (`95`), `E` (`15` with reasons), `F` (`191 loaded • 9 resolved / 72 expired`, including `5 WIN_TP2`, `4 LOSS_SL`, `72 EXPIRED` — note browser report counted `"EXPIRED"` token across both State and Outcome columns).
- **Host-verified latest screenshot:** [final_step_26.png](file:///C:/Users/palvi/.gemini/antigravity/brain/7a12617c-3b8e-412f-9f55-9a9d958bdbd6/browser_evidence/eee0d680-9e2e-4eee-87ba-c978f20de1e4/final_step_26.png) (`/crypto-futures` Tab 3 showing `WS LIVE`, `NOT READY FOR LIVE`, `517` eligible, `16` analyzed, `A`–`D` sections).

---

## 20. Existing Forex Regression Results

- `test_opportunities.py`: `2 passed` (verified fail-closed default + calibrated lifecycle tracking).
- `test_opportunity_hunter.py`: `4 passed` (verified Hunter 80% gate still blocks bypass cleanly with structured `HUNTER_80PCT_GATE_BLOCKED`).
- `test_pnl_reset_and_hunter_threshold.py`: passed inside 40-test run.
- Live `FOREX_MT5` tab verified working in browser (`16003/382`, `MT5 Broker Terminal (MetaQuotes-Demo)`).

---

## 21. Execution Safety Verification

- `shadow_mode = true`, `live_trading_enabled = false`, `real_trading_authorized = false`, `adapter_capability = DATA_ONLY`.
- SQLite order/history counts unchanged: `mt5_synced_deals = 27`, `m19_trades = 16`, `exch_orders = 0`.
- `POST /api/v1/opportunities/best/prepare-demo-order` rejects any `CRYPTO_FUTURES` / `binance_futures_public` / `SHADOW` / `DATA_ONLY` candidate with HTTP `403` before any MT5 tick or lot-sizing call (`test_21_crypto_to_mt5_execution_isolation`).
- No DEMO or LIVE order placed.

---

## 22. Remaining Technical Blockers (Outside Phase 18.1 Scope)

1. **`0/50` validated strategies (`VALIDATED_OOS`)**: Existing `H1` validations have zero passing runs, and `M15` validations have not been executed yet (`NOT_TESTED`).
2. **Insufficient resolved forward outcomes for probability calibration**: `9/30` resolved win/loss shadow outcomes (`60+` required for promotion plus Brier check).
3. **TP1 R:R vs authoritative `min_reward_risk = 1.80`**: Current Crypto Futures `M15` strategies produce `TP1` R:R `1.40–1.60`, which fails the authoritative `1.80` minimum (must be addressed in strategy research, NOT by lowering risk rules).
4. **Simultaneous opposing signals** generated by independent strategy families on `HOMEUSDT`, `BTWUSDT`, and `BTCUSDT` (correctly flagged and blocked by Phase 18.1 qualification gates).
5. **Crypto Futures execution adapter remains `DATA_ONLY`** (Binance Futures Demo API keys not configured/authorized).
6. **Live browser fault-injection for Test F** was not executed against a stopped backend (unit-tested in `test_18_api_error_handling_no_forex_fallback`).
7. **Note on frontend polling after final `engine.py` polish**: The `mislabelled: 0` fix was backend-only and verified via live API (`task-12017`); no second browser screenshot was captured solely for that label change.
