# Phase 21 — Final Acceptance Report
## Personal Capital & Account Intelligence

**Branch:** `fix/cf-signal-clarity-and-performance`
**Base Commit:** `ff2afb7` (Phase 20 complete)
**Patch Applied:** `phase21_capital_profiles.patch` (`git apply --check` passed with zero conflicts; 7 files, `+407` lines)
**Safety Lock:** `live_trading_enabled = false` | `real_trading_authorized = false` | `execution_allowed = false` (**`0` orders placed**, zero existing M18 risk thresholds modified)
**Final Real-Account Verdict:** **`NOT_READY_FOR_LIVE`**
**Phase 22:** Not started automatically.

---

## 1. Integrated Files
- **New Backend Core:** [capital_profiles.py](file:///E:/AI%20tool%20for%20tr/backend/app/core/capital_profiles.py) — strict Pydantic `CapitalProfile` (`extra="forbid"`, `allow_inf_nan=False`, `Decimal` precision, limit hierarchy validation) + `profile_view()` clamping effective limits to the stricter of manual profile, M18 `risk_engine.settings`, and `risk_authority.config`.
- **New Backend API:** [capital_routes.py](file:///E:/AI%20tool%20for%20tr/backend/app/api/capital_routes.py) — `GET /api/v1/capital/{venue}/profile`, `PUT /api/v1/capital/{venue}/profile`, `GET /api/v1/capital/{venue}/broker` (read-only; strips `login` and authenticated request details).
- **Modified Backend Wiring:** [main.py](file:///E:/AI%20tool%20for%20tr/backend/app/main.py) (`+2` lines), [sqlite_store.py](file:///E:/AI%20tool%20for%20tr/backend/app/persistence/sqlite_store.py) (`+7` lines — `save_capital_profile` / `load_capital_profile` via existing M18 `_save_risk_kv` / `_load_risk_kv`).
- **New Frontend Dashboard:** [page.tsx](file:///E:/AI%20tool%20for%20tr/frontend/src/app/capital/page.tsx) — **My Trading Account & Capital** with separate `BINANCE_FUTURES` and `MT5` tabs, read-only broker snapshot viewer, manual draft copy button, unsaved-change indicator, and `EXECUTION BLOCKED · PLANNING ONLY` status.
- **Modified Frontend Nav:** [TerminalShell.tsx](file:///E:/AI%20tool%20for%20tr/frontend/src/components/TerminalShell.tsx) (`+1` line — link to `/capital` under *Execution & Risk*).
- **New Unit Tests:** [test_phase21_capital_profiles.py](file:///E:/AI%20tool%20for%20tr/backend/tests/test_phase21_capital_profiles.py).

---

## 2. Verification Results (Actual Tool Outputs)

| Check | Command / Evidence | Result | Status |
| --- | --- | --- | --- |
| Patch compatibility | `git apply --check phase21_capital_profiles.patch` | Exit `0`, zero conflicts | **PASS** |
| Targeted Phase 21 tests | `pytest tests/test_phase21_capital_profiles.py -v` | **`5 passed in 1.36s`** | **PASS** |
| Full 47-suite regression | `pytest` (47 suites, Phase 01–21 + M15/M18/M19/M21/quant/stress) | **`188 passed, 0 failed, 281 warnings in 138.23s`** | **PASS** |
| TypeScript check | `npx tsc --noEmit` (`frontend/`) | Exit `0` | **PASS** |
| Production build | `npm run build` (`frontend/`) | Exit `0`, **`28/28` routes** (`/capital` `3.01 kB` / `300 kB` First Load JS) | **PASS** |
| Live API — Binance profile | `GET /api/v1/capital/BINANCE_FUTURES/profile` | `200`, `PROFILE_REQUIRED`, `execution_allowed: false` | **PASS** |
| Live API — MT5 profile | `GET /api/v1/capital/MT5/profile` | `200`, `PROFILE_REQUIRED`, `execution_allowed: false` | **PASS** |
| Live API — Binance broker | `GET /api/v1/capital/BINANCE_FUTURES/broker` | `200`, `UNAVAILABLE`, `execution_allowed: false` (no DPAPI creds) | **PASS** |
| Live API — MT5 broker | `GET /api/v1/capital/MT5/broker` | `200`, `CONNECTED`, `DEMO`, `USD`, `balance=96033.43`, `equity=96033.43`, `available_margin=96033.43`, `used_margin=0.0`, `execution_allowed: false` (`login` stripped) | **PASS** |
| SQLite restart persistence | Fresh `SQLiteStore` reopen on temp DB | `BINANCE_FUTURES` (`budget=3.80000000`, `eff_risk=0.4`) & `MT5` (`budget=20.00000000`, `eff_risk=0.4`) isolated & persisted, `execution_allowed=false` | **PASS** |
| Electron desktop visual UI | Native Electron window & `desktop/dist/` rebuild | Not executed in this session | **`ELECTRON_VERIFICATION_PENDING`** |

---

## 3. Failed Tests & Honest Observations
- **Failed tests:** **`0`** (all `188/188` passed).
- **MT5 `/health` nuance:** `mt5.status` reported `terminal_open_no_session` (`terminal.trade_allowed = true`, `account.trade_allowed = false`), while `services.mt5.get_account_info()` returned the DEMO balance `96033.43 USD` read-only. Re-authenticate the MT5 terminal session before any future authorized DEMO execution test.
- **No production data mutated:** Persistence tests used an isolated temporary SQLite file so no fake manual capital profiles were written to `data/sqlite/trading_system.db`.

## 4. Remaining Blockers
1. **Electron visual acceptance (`ELECTRON_VERIFICATION_PENDING`):** Rebuild/verify `/capital` inside the physical native Electron desktop window (`desktop/dist/`).
2. **Binance Futures DEMO credentials (`BINANCE_DEMO_CREDENTIALS_REQUIRED`):** Configure DPAPI vault credentials if you want read-only Binance account snapshots.
3. **Existing Phase 20 blockers unchanged:** GitHub repo `palvisheshpal626-oss/auto-trade-auto-signals-` is still **PUBLIC** (flip to Private before pushing), low disk space on `E:` (~`4.6 GB` free), no strategy has passed cost-robust OOS validation (`G04`/`G07`–`G12`), legal eligibility unverified (`G24`), and `LIVE` authorization remains disabled (`G25`).
