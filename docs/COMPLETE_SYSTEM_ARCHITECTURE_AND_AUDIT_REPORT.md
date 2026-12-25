# Complete System Architecture & Audit Report

**Date:** 2026-12-20  
**Project:** `E:\AI tool for tr`  
**Mode:** `MT5_DEMO` (`allow_live_execution = false`, MetaQuotes-Demo login `5060453829`)  
**Audit Scale:** `exhaustive` (live API probes, SQLite inspection, live read-only MT5 inspection, code inspection, full 165-test baseline + 31-test post-fix suite, frontend `tsc --noEmit`).

---

## 1. Module Dependency Diagram

```mermaid
flowchart TD
    MT5["MetaTrader 5 DEMO (5060453829)"] --> M01["M01 MarketDataEngine"]
    M01 --> M02["M02 MultiMarketScannerEngine"]
    M01 --> M03["M03-M04 ChartAnalysisEngine"]
    M01 --> M05["M05-M06 SMCEngine"]
    M01 --> M07["M07-M08 OrderFlowEngine"]
    NEWS["M09-M10 NewsMacroEngine"] --> M11["M11 AIEngine (15 Agents + RAG)"]
    M03 --> M12["M12-M14 StrategyPlatformEngine"]
    M05 --> M12
    M07 --> M12
    M11 --> M12
    M02 --> OPP["GlobalOpportunityEngine + Hunter"]
    M12 --> OPP
    QUANT["QuantResearchEngine (MetaLabeling/Regime)"] --> OPP
    OPP --> FM["FundManager"]
    FM --> M18["M18 IndependentRiskEngine (25 Rules)"]
    M18 --> M19["M19 MT5ExecutionEngine"]
    M19 --> MT5
    MT5 --> SYNC["MT5AccountSync (5s)"]
    SYNC --> DB[("SQLite WAL + DuckDB")]
    M19 --> M20["M20 PortfolioAnalyticsEngine"]
    M19 --> M21["M21 SelfLearningEngine"]
    AUTO["AutonomousMasterController"] --> FM
    FWD["ForwardTestMonitor (XAUUSD H1)"] --> M18
    DB --> MOTI["MOTI Voice Intelligence + Piper TTS"]
    M22["FastAPI (8000) + Next.js (3000) + Electron"] --> MOTI
```

---

## 2. M01–M24 Module Status Inventory

| Module | Name | Router / Primary Files | DB Tables | Live Status | Evidence |
|---|---|---|---|---|---|
| M01 | Market Data Engine | `market_data/engine.py`, `mt5_service.py` | `m01_ingestion_checkpoints`, `m01_rejected_records`, `m01_sync_outbox` | WORKING_AND_VERIFIED | `executed`: MT5 connected (`5060453829`), 13,087 broker symbols discovered |
| M02 | Multi-Market Scanner | `scanner/engine.py`, `scanner_routes.py` | `m02_scanner_state`, `m02_watchlists` | WORKING_AND_VERIFIED | `executed`: `scheduler_running: true`, progressing across batches (`8762/13087`); `0` tradable on Sunday market close |
| M03–M04 | Chart Intelligence & TA | `intelligence/chart_ta/`, `analysis_routes.py` | — | WORKING_AND_VERIFIED | `executed`: `XAUUSD` M15 120-bar analysis verified; `pytest` `test_m03_m04_chart_ta.py` passed |
| M05–M06 | Price Action & SMC | `intelligence/smc_pa/`, `smc_routes.py` | — | WORKING_AND_VERIFIED | `executed`: `test_m05_m06_smc.py` passed in 165-test baseline |
| M07–M08 | Order Flow | `intelligence/order_flow/`, `order_flow_routes.py` | — | WORKING_AND_VERIFIED | `executed`: `test_m07_m08_order_flow.py` passed in 165-test baseline |
| M09–M10 | News & Macro Calendar | `intelligence/news_macro/`, `news_calendar_routes.py` | `m09_news_articles` (`313`), `m10_economic_events` (`0`) | PARTIALLY_WORKING | `executed`: 313 articles loaded; `gdelt_api` logged transient warning; `m10_economic_events: 0` |
| M11 | AI/ML & 15 Specialist Agents | `ai_engine/`, `ai_routes.py` | — | WORKING_AND_VERIFIED | `executed`: CPU mode (`ollama=False`, `rag_docs=3`); `test_m11_ai_agents_rag.py` passed |
| M12–M14 | Strategy Library & Voting | `strategies/`, `strategy_routes.py` | `strategy_validation_gate` (`240`) | WORKING_AND_VERIFIED | `executed`: 241 strategies loaded across 14 categories; all 240 gate rows `INSUFFICIENT DATA` (`demo_eligible: false`) |
| M15 | Backtest Lab | `research/engine.py`, `backtesting_routes.py` | `m15_backtest_runs` (`251`), `m15_strategy_validation` (`12`) | WORKING_AND_VERIFIED | `executed`: `test_m15_backtesting.py` passed |
| M16 | Optuna Optimizer | `research/optimizer/`, `optimizer_routes.py` | `m16_studies` (`24`), `m16_candidates` (`24`) | WORKING_AND_VERIFIED | `executed`: `test_m16_optimizer.py` passed |
| M17 | Paper Trading | `paper_trading/`, `paper_routes.py` | `m17_account`, `m17_orders` (`60`), `m17_positions` (`20`), `m17_trades` (`32`) | WORKING_AND_VERIFIED | `executed`: `virtual_default` balance `$10,533.29` |
| M18 | Independent Risk Engine | `risk/engine.py`, `risk_routes.py` | `m18_approvals` (`52`), `m18_rejections` (`166`), `m18_audit` (`278`) | WORKING_AND_VERIFIED | `executed`: Fixed `/api/v1/risk/overview` cap (`100` -> `166`); 25 rules active; `test_m18_risk_engine.py` passed |
| M19 | MT5 Execution Engine | `execution/engine.py`, `account_sync.py`, `phase_manager.py` | `m19_orders` (`28`), `m19_positions` (`13`), `m19_trades` (`16`), `mt5_synced_deals` (`27`) | WORKING_AND_VERIFIED | `executed`: `MT5_DEMO` enforced, `allow_live_execution=false`; fixed 4 bugs in `phase_manager.py` |
| M20 | Portfolio Analytics | `analytics/`, `platform_routes.py` | `pnl_reporting_state`, `pnl_snapshots` (`2`) | PARTIALLY_WORKING | `executed`: `/api/v1/portfolio/report` defaults to `PAPER` (`$10,533.29`) while M19 runs `MT5_DEMO` (`$96,033.43`) |
| M21 | Self-Learning Engine | `learning/engine.py`, `platform_routes.py` | `m21_shadow_outcomes` (`1055`), `m21_trade_intelligence` (`45`), `m21_mistake_lessons` (`23`) | WORKING_AND_VERIFIED | `executed`: Removed 10 duplicate routes in `platform_routes.py`; fixed `shadow_observations_count` (`200` -> `1055`) |
| M22 | FastAPI + Next.js + Electron | `main.py`, `frontend/`, `desktop/` | — | WORKING_AND_VERIFIED | `executed`: Backend `8000` healthy, frontend `3000` `200 OK`, `tsc --noEmit` `0` errors; NSIS app installed |
| M23–M24 | Audit Logs & Storage/Sync | `persistence/`, `core/audit.py` | `m23_system_logs` (`61`), `m01_sync_outbox` (`6`) | PARTIALLY_WORKING | `executed`: SQLite WAL + DuckDB healthy; Redis unavailable (optional), Supabase not configured |
| MOTI | Voice Intelligence & TTS | `voice/`, `voice_routes.py` | `voice_knowledge_docs` (`37`) | WORKING_AND_VERIFIED | `executed`: Fixed `sq._connect()` bug in `_answer_signal_pipeline()`; 17/17 voice tests pass; Piper WAV ready; physical speaker audio not assessed in headless session |

---

## 3. Defects Found & Repaired in This Audit

1. **Duplicate API Routes (`backend/app/api/platform_routes.py`):** Removed 10 verbatim copy-paste duplicate `/api/v1/learning/*` routes and duplicate `LearningOptimizePayload` (`learning_route_paths: 15` unique paths verified via `/openapi.json`).
2. **Truncated DB Counts (`backend/app/risk/engine.py`, `backend/app/learning/engine.py`):**
   - `/api/v1/risk/overview` reported `rejections_count: 100` instead of SQLite `166` (repaired; now returns `166` with `rejections_count_in_memory: 100`).
   - `/api/v1/learning/overview` reported `shadow_observations_count: 200` instead of SQLite `1055` (repaired; now returns `1055` with `shadow_observations_loaded: 200`).
3. **4 Silent Bugs in `backend/app/execution/phase_manager.py`:**
   - `_load_risk_rejections()` queried nonexistent `m18_risk_approvals` instead of `m18_rejections WHERE rejected_at_utc >= ?`.
   - `services.risk` corrected to `services.risk_engine`.
   - `md_eng.registry` corrected to `md_eng.symbols`.
   - `broker_connection.connected` corrected to check `health.get("status") == "connected"`.
   - Added `broker_reconciled_summary` from `mt5_synced_deals`.
4. **MOTI `sq.conn` Bug (`backend/app/voice/intelligence.py`):** `_answer_signal_pipeline()` accessed nonexistent `sq.conn` instead of `sq._connect()`, hiding `CYCLE_13_FRESH_DEMO`, M18 counts (`52/166`), and reconciled broker deal totals (`27` deals, `12` unique positions, `-$3,966.57`).
5. **3 Stale Baseline Test Failures:**
   - `test_opportunity_hunter.py` and `test_pnl_reset_and_hunter_threshold.py` lacked `model_version` required by `hunter.py`'s strict safety guard (`if not model_version: cal_status = "UNCALIBRATED"`). Updated fixtures without weakening `hunter.py`.
   - `test_bulk_and_autotrader.py` slept a fixed `0.25s`; changed to poll up to `2.0s` while keeping `assert st.state == "COMPLETED"`.
