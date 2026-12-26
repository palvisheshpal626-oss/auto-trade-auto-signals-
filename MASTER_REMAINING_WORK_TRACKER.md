# Master Remaining Work Tracker

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance`
**HEAD:** `79ba19b` (plus this tracker commit)
**Current Readiness:** **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`MANUAL_SIGNAL_NOT_READY`** | **Live Manual Signal: `WAIT`**
**Phase 61:** NOT CREATED (per safety lock)

---

## 12-Item Master Checklist (Tool-Verified Evidence Only)

| # | Task | Status | Exact Verified Evidence / Remaining Action |
| ---: | :--- | :--- | :--- |
| 1 | Scanner speed and market-data freshness repair | `IMPLEMENTING` | `engine.py` raised `ws_max_symbols: 12→36` & `max_symbols: 10→20` (`b3983e0`). Restart FastAPI backend when convenient to measure 3-cycle post-restart benchmark. |
| 2 | Complete professional signal component redesign | `FUNCTIONALLY_TESTED` | `UI v2.0` palette (`#080C16`–`#00E5FF`–`#A855F7`, `c138906`) + redesigned 3-second `CryptoFuturesOpportunityCard.tsx` (`BUY/SELL/WAIT`, 4 tiles, plain-English summary, collapsed `View Full AI Analysis`, `407eb88`). Live `GET /`, `/opportunities`, `/capital` `HTTP 200`, `BUILD_ID=F6VANnSLENC6b_dz5JN2l`. |
| 3 | Strategy entry, stop-loss and take-profit optimization | `IMPLEMENTING` | Forensic root cause pinned (`CF_MTF_CONFLUENCE` v1.0.0 `tp1_r=1.6`); `STRATEGY_V2_RESEARCH_PARAMS` (`tp1_r=1.85–1.90`) verified in `adaptive_strategy_selector.py`. Frozen v1.0.0 strategies preserved. |
| 4 | Incorrect calibration reporting repair | `VERIFIED` | `probability_engine.py` (`b3983e0`) enforces **`bss > 0.0`** vs train base rate (fixed false `brier < 0.25` bug), else returns `CALIBRATED_PROBABILITY_UNAVAILABLE`. `56/56` targeted pytest passed. |
| 5 | Independently validated economic probability | `FAILED_VALIDATION` | Strict 3-way purged `ETHUSDT H1 24h` (`eval_n=3,714`): `y_long` `AUC=0.5074`, `y_short` `AUC=0.5283`, all `BSS < 0` (`a156d84`). |
| 6 | Independent strategy profitability | `FAILED_VALIDATION` | `XRPUSDT H1 SHORT_ONLY` challengers registered in `data/research/xrp_challengers_v1.json` (`MIN_HOLD_24H`: `PF=1.604`→`1.238` at `60 bps`; `TRAIL_ARM3.0_DIST2.5_MIN24`: `60.0%` WR / `PF=1.538` / DD `-9.84%`→`PF=1.124` at `60 bps`). Exploratory only — not promoted. |
| 7 | Remaining functional research integrations | `BLOCKED_EXTERNAL_DEPENDENCY` | `5/5` isolated CPython `3.11.17` venvs healthy via `ResearchEnvRouter` (`fincept`, `VectorBT 1.2.3`, `PySR 2.7.3 + Julia 1.13.5`, `Qlib 0.9.7 + LightGBM 4.7.0 + MLflow 3.19.0`, `NautilusTrader 1.221.0`, `HftBacktest 2.4.4`). `Cryptofeed` (MSVC Build Tools absent) & `RD-Agent` (no Ollama/API key & `~3.2 GB` free RAM) remain blocked. |
| 8 | Continuous prospective economic validation | `WAITING_FOR_ELAPSED_TIME` | `AITradingTerminal_ShadowSupervisor` `Running` (`cycle=47`, `hb=44` at `15:52:05Z`, `PID=16532`). `C01` `POSITION_OPEN` (`virt-100usdt` equity `100.505316`, `open=1`, `pending=9`, `closed=0`). Synchronized L2 archive verified (`5/5` symbols, `576` rows, `0` gaps). |
| 9 | Automatic balance-only capital management | `FUNCTIONALLY_TESTED` | `/capital` redesigned (`79ba19b`): single balance input, 9 presets (`10–10,000 USDT`), `Save Balance`, `Analyze My Capital`, collapsed `Advanced Settings`. Live `POST /api/v1/capital/size-preview` verified: `100 USDT` → `HTTP 200` (`6.79s`, `cf-money-management-v22.0.0`), `0`/`-10` → `HTTP 422`. |
| 10 | Native Electron deployment and verification | `OPERATOR_VERIFICATION_REQUIRED` | Production web build green (`28/28` routes). Electron installer rebuild, interactive screenshots (`1366×768` / `1920×1080`), and window checks require operator run. |
| 11 | MOTI personal trading intelligence | `OPERATOR_VERIFICATION_REQUIRED` | Automated tests passed (`534/534` at `a156d84`). Physical microphone wake-word and audible speaker checks require operator verification. |
| 12 | Manual real-account signal certification | `BLOCKED_EXTERNAL_DEPENDENCY` | Blocked by Gates #5, #6, #8, #10, #11. Maintain **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** and **`WAIT`**. |

## Live Backend API Snapshot (`2026-12-26T15:53:47Z`)

- `GET /api/v1/system/status` → **`HTTP 200`** (`3.41s`, `status: "healthy"`, `trading_mode: "PAPER"`)
- `GET /api/v1/shadow-live/status` → **`HTTP 200`** (`2.76s`, `hb=44`, `cycle=47`, `status: "ALIVE_CONTINUOUS"`, `PID=16532`)
- `POST /api/v1/capital/size-preview` (`100 USDT`) → **`HTTP 200`** (`6.79s`, `cf-money-management-v22.0.0`)
- `GET /api/v1/shadow-live/ws-status` → timed out at `15.03s` under concurrent load (honest finding for read-path optimization)

## Immutable Safety Locks

`shadow_mode=true` | `live_trading_enabled=false` | `real_trading_authorized=false` | `auto_promotion_applied=false` | `adapter_capability=DATA_ONLY` | `min_reward_risk=1.80` | `execution_allowed=false` | **No public GitHub push** | **No Phase 61**.
