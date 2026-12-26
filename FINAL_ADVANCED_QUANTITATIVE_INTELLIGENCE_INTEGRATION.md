# Final Advanced Quantitative Intelligence Integration Report

**Project:** `E:\AI tool for tr`
**Branch:** `fix/cf-signal-clarity-and-performance`
**Baseline Commit:** `196aca4`
**Report Date:** `2026-12-26` (UTC)
**Readiness Status:** `LEVEL 2 — SHADOW_RESEARCH_SIGNALS` | `NO_VALIDATED_ECONOMIC_EDGE` | `CALIBRATED_PROBABILITY_UNAVAILABLE` | `MANUAL_SIGNAL_NOT_READY` | Live Manual Signal: **`WAIT`**
**Phase 61:** NOT CREATED (per operator lock)

---

## 1. Continuous Autonomous Runtime Verification

- **Scheduled Task:** `AITradingTerminal_ShadowSupervisor` (`State: Running`, no duplicate created; started `2026-12-26 20:26:27 +05:30` / `14:56:27Z`, `LastTaskResult: 267009`).
- **Active Owned Processes:**
  - `scripts/shadow_supervisor.py` (`PID=7120 / 5004`)
  - `scripts/shadow_ws_monitor.py --continuous --cycle-sec 15` (`PID=20736 / 17784`) — latest `run_ws_persistent()`
  - `scripts/shadow_live_worker.py --interval-sec 300` (`PID=9740 / 16532`)
- **Recorded Windows Restart Monitoring Gap:**
  - Last pre-restart cycle: `2026-12-26T13:53:42.032835+00:00` (`cycle=35`, `hb=32`, `PID=17144`)
  - First post-restart cycle: `2026-12-26T14:56:40.080872+00:00` (`cycle=36`, `hb=33`, `PID=16532`)
  - **Gap duration:** ~`62 minutes 58 seconds` (`13:53:42Z` → `14:56:40Z`). Zero fabricated fills or observations during downtime.
- **Verified Heartbeat Advancement:**
  - `cycle=36`, `hb=33` (`14:56:44.636274Z`, `new_preds=4`)
  - `cycle=37`, `hb=34` (`15:01:46.305015Z`, `new_preds=4`)
  - `cycle=38`, `hb=35` (`15:06:47.970433Z`, `new_preds=0`)
- **Persistent WebSocket (`shadow_ws.log`):**
  - `raw_events: 271,161` | `persisted_events: 271,161` (**100% persisted**) | `trade_events: 25,043` | `eth_bid: 1576.44`
  - `reconnect_count: 8` (auto-recovered transient drops) | `max_gap_sec: 13.522 s` | `connection_uptime_sec: 97.31 s`
- **Preserved C01 Position & `virt-100usdt` Virtual Account (`2026-12-26T14:58:04Z`):**
  - `lvb-C01-ETHUSDT-H1-1798261200000`: **`POSITION_OPEN`** @ `1558.97`, SL `1528.8784`, TP `1622.4832`, `planned_net_rr=1.9574`
  - `virt-100usdt`: `equity=100.505316`, `floating_pnl=+0.505316`, `fees_paid=0.024164`, `reserved_risk=0.999753 <= 1.00`, `open=1`, `pending=9`, `closed=0`, `broker_pnl_delta=0.0`.

---

## 2. System Resource Preservation

| Metric | Value (Verified Post-Install & Live Runtime) |
| :--- | :--- |
| `AutomaticManagedPagefile` | `True` (`C:\pagefile.sys` `15,872 MB` allocated) |
| Physical RAM (`Free / Total`) | `3,405.5 / 15,599.4 MB` |
| Virtual Commit (`Free / Total`) | `14,400.4 / 31,471.4 MB` |
| `E:` Free Space | `33.17 GB` |

---

## 3. Isolated Multi-Environment Research Adapter (`ResearchEnvRouter`)

Created production-safe allowlisted subprocess router with zero heavy library imports in FastAPI:
- **Router:** `backend/app/crypto_futures/research_env_router.py` (`ROUTER_VERSION="1.0.0"`)
- **Worker:** `research_envs/router_worker.py` (read-only DuckDB, JSON stdin → single-line JSON stdout, strict allowlist, bounded timeouts)
- **All 5 Isolated CPython `3.11.17` Environments Verified Healthy (`ok: true`, `uv pip check RC=0`):**

| Env Key | Path | `uv pip check` | Verified Versions via `ResearchEnvRouter` |
| :--- | :--- | :--- | :--- |
| `fincept` | `research_envs\fincept` | `37` pkgs (`RC=0`) | `catboost 1.2.10`, `pypfopt 1.6.0`, `ruptures v1.1.10`, `numpy 2.4.6` |
| `quant` | `research_envs\py311_quant` | `82` pkgs (`RC=0`) | `vectorbt 1.2.3`, `pysr 2.7.3`, `duckdb 2.0.1`, `numpy 2.4.6`, `trafilatura 2.4.0`, `htmldate 1.11.0` + Julia `1.13.5` |
| `qlib` | `research_envs\py311_qlib` | `191` pkgs (`RC=0`) | `qlib 0.9.7`, `lightgbm 4.7.0`, `mlflow 3.19.0`, `duckdb 2.0.1` |
| `exec` | `research_envs\py311_exec` | `15` pkgs (`RC=0`) | `nautilus_trader 1.221.0`, `duckdb 2.0.1`, `pandas 2.3.3` |
| `hft` | `research_envs\py311_hft` | `45` pkgs (`RC=0`) | `hftbacktest 2.4.4`, `duckdb 2.0.1`, `numpy 2.2.6` |

---

## 4. Remaining Blockers Resolved & Honestly Classified

| Library | Status | Verified Result / Exact Blocker |
| :--- | :--- | :--- |
| **HftBacktest `2.4.4`** | **`FUNCTIONALLY_INTEGRATED`** (previously blocked) | DNS resolved cleanly; installed `45` pkgs (`HFT_INSTALL_RC=0`, `HFT_CHECK_RC=0`). Replayed **real synchronized L2 depth Parquet** (`3` files, `576` total rows, `129` `BTCUSDT` rows → `258` `event_dtype` events) via `HashMapMarketDepthBacktest` with `10ms/10ms` latency, `power_prob_queue_model(2.0)`, `maker=-1bp / taker=4bp`, `mean_spread_bps=0.0203` (`2.535 s`, `HFT_TEST_RC=0`). Full historical L2 depth validation remains **`PENDING_REAL_ELAPSED_TIME`** (22s initial capture). |
| **Cryptofeed `2.4.1`** | **`BLOCKED_EXTERNAL_DEPENDENCY`** | Requires Microsoft Visual C++ 14.0+ Build Tools to compile `order-book==0.6.1` (`CL_EXE=False`, `VS_WHERE=False`). Native Binance USD-M WebSocket feed remains active in `scripts/shadow_ws_monitor.py` + synchronized L2 in `scripts/shadow_l2_collector.py`. |
| **RD-Agent** | **`BLOCKED_EXTERNAL_DEPENDENCY`** | `OLLAMA=False`, `OPENAI_API_KEY_SET=False`, `ANTHROPIC_API_KEY_SET=False`, `GEMINI_API_KEY_SET=False`, `DEEPSEEK_API_KEY_SET=False`. No external API purchased; no LLM calls fabricated. |

---

## 5. Continuous Synchronized L2 Depth Collector

- **Script:** `scripts/shadow_l2_collector.py` (official Binance USD-M `@depth@100ms` + REST `/fapi/v1/depth?limit=100` `U`/`u`/`pu`/`lastUpdateId` sync, gap detection & resync, top-5 & top-20 imbalance, Zstd Parquet archive under `data/archives/l2_depth/`).
- **Live Verification Run (`L2_RC=0`, `22.38 s`):**
  - `5/5` symbols **`synced: true`**, **`gap_count: 0`**, **`resync_count: 1`** (`BTCUSDT`: `531/585` levels, `ETHUSDT`: `750/699`, `SOLUSDT`: `180/169`, `XRPUSDT`: `146/129`, `BNBUSDT`: `231/145`).
  - `events_received: 634`, `rows_persisted: 576` (`is_synchronized_l2: true`), `3` Zstd Parquet files written.

---

## 6. Quantitative Research Results (Honest, Unfiltered)

### 6.1 PySR Frozen `ETHUSDT` H1 Formula — Non-Overlapping Audit (`ResearchEnvRouter`)
- **Formula:** `-0.013194601 + (abs(ret_24) * ((-0.013194601 - ret_24) - ret_24))`
- **Previous overlapping slice:** `28` bars, `corr=+0.16414`, `+3.0145%`, `60.71%` WR.
- **Independent non-overlapping `626` × 24h windows:** `corr=-0.03073`, `rmse=0.036349` vs zero baseline `0.033429`, `6` signals, mean net **`-0.1081%`**, WR **`50.0%`**.
- **Decision:** **`REJECTED / NOT_PROMOTED`** (overlapping-horizon illusion disproved).

### 6.2 Qlib Multi-Day Lower-Turnover Study (5 Crypto D1 Perpetuals, `20 bps` RT)
- **Drawdown Unit Fix:** Previous `qlib.contrib.evaluate.risk_analysis` `-1.35653` was **additive cumsum drawdown**; true multiplicative equity drawdowns are reported below.

| Hold Days | Rebalances | Mean IC | Gross LS Cum | Net 20 bps LS Cum | True Max DD | Net WR |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `1` | `588` | `+0.00626` | `-10.84%` | `-72.53%` | `-72.70%` | `38.95%` |
| `3` | `196` | `-0.01472` | `-30.44%` | `-53.05%` | `-50.82%` | `41.84%` |
| `5` | `118` | `-0.02162` | `-25.84%` | `-41.48%` | `-41.03%` | `44.92%` |
| `7` | `84` | `-0.01347` | `-21.30%` | `-33.52%` | `-35.91%` | `40.48%` |

- **Decision:** **`REJECTED / NOT_PROMOTED`** (lowering turnover halves cost drag, but gross returns remain negative at every horizon).

### 6.3 VectorBT `1.2.3` Challenger Suite (`SL=3%`, `TP=6%`, `20 bps` RT)

| Symbol | TF | Direction | `SMA200 & RVOL>=1.15` | Trades | WR | PF | Total Return | Max DD | Sharpe |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `BTCUSDT` | H4 | `LONG_SHORT` | `False` | `118` | `40.68%` | `1.132` | `+30.97%` | `-38.76%` | `0.529` |
| `BTCUSDT` | H4 | `LONG_SHORT` | `True` | `19` | `31.58%` | **`0.774`** | `-11.08%` | `-17.67%` | `-0.338` |
| `SOLUSDT` | H1 | `SHORT_ONLY` | `False` | `169` | `37.87%` | `0.906` | `-19.72%` | `-43.64%` | `-0.156` |
| `SOLUSDT` | H1 | `SHORT_ONLY` | `True` | `35` | `40.00%` | `1.107` | `+7.18%` | `-26.22%` | `0.317` |
| `XRPUSDT` | H1 | `SHORT_ONLY` | `False` | `184` | `39.13%` | `1.103` | `+25.38%` | `-26.69%` | `0.551` |
| `XRPUSDT` | H1 | `SHORT_ONLY` | `True` | `48` | **`45.83%`** | **`1.383`** | `+26.77%` | `-15.93%` | `0.789` |

- **Cross-Engine Agreement:** Confirms prior SL-first rejection of filtered `BTCUSDT H4 LS` (`PF 0.988` → `0.774`). `XRPUSDT H1 SHORT_ONLY` filtered (`PF=1.383`, `45.83%` WR) is the strongest exploratory candidate, still below mandatory `PF >= 1.50`, `WR 60–70%`, and `DD <= 10%` acceptance gates.

### 6.4 NautilusTrader `1.221.0` Extended OCO Bracket Replay (`BTCUSDT-PERP.BINANCE`, `2,000` H4 Bars)
- **Execution (`0.55 s`):** `17` LONG + `11` SHORT entries = `28` OCO brackets (`SL=3%`, `TP=6%`) → **`56 FILLED`**, **`28 CANCELED`**, `28` positions.
- **Equity:** `10,000.0000` → **`9,730.3411 USDT`** (`net_pnl_usdt=-269.6589`, `net_return_pct=-2.6966%`).
- **Data Limitation:** OHLCV H4 bar replay only (continuous L2 collection started `2026-12-26T14:58Z`).

---

## 7. Regression Verification

- `backend/tests/test_p43_executable_accounting_guard.py`: **`2 passed in 1.26s`**.
- `ResearchEnvRouter` E2E: **`5/5` isolated environments healthy (`ok: true`)**.

---

## 8. Immutable Safety Locks

- `shadow_mode=true`
- `live_trading_enabled=false`
- `real_trading_authorized=false`
- `auto_promotion_applied=false`
- `adapter_capability=DATA_ONLY`
- `min_reward_risk=1.80`
- `execution_allowed=false`
- **Public GitHub remote (`https://github.com/palvisheshpal626-oss/auto-trade-auto-signals-`):** **NOT pushed** (local commit only).
- **No Phase 61 created.**
- **Final Signal Gate:** **`LEVEL 2 — SHADOW_RESEARCH_SIGNALS`** | **`MANUAL_SIGNAL_NOT_READY`** | Live Manual Signal: **`WAIT`**.
