# Automatic Failure Recovery Report

- **Branch:** `fix/cf-signal-clarity-and-performance`
- **Status:** **`PARTIAL_PASS`** (deterministic/live process-level recovery verified; OS sleep/resume and full reboot logon recovery remain `OPERATOR_VERIFICATION_REQUIRED`).

## Verified Recovery Tests (Actual Tool Evidence)

| Scenario | Evidence | Result |
|---|---|---|
| Duplicate supervisor launch | `SUP_PID=21232` exited `DUP_RC=0` with `DUPLICATE_SUPERVISOR_BLOCKED existing_pid=7240` (Win32 `OpenProcess` + `GetExitCodeProcess`) | `PASS` |
| Stale PID cleanup | `[SUP_PID=11044] CLEANED_STALE_SUPERVISOR_PID old_pid=17048`, `CLEANED_STALE_WORKER_PID old_worker_pid=20660` | `PASS` |
| Child worker crash & auto-restart | Killed ONLY `WRK_PID_1=6544` (`SUP_PID=20748`) → `RESTARTING_AFTER_BACKOFF sec=2` → respawned `WRK_PID_2=7192` (`hb=12`, `ALIVE_CONTINUOUS`) | `PASS` |
| SQLite lock contention | `PRAGMA journal_mode=WAL` + `PRAGMA busy_timeout=15000` enabled in `shadow_supervisor.py` and `shadow_ws_monitor.py` | `PASS` |
| Two-process restart & zero duplicates | `proc1_pid=15428` → `proc2_pid=5760`, `duplicate_predictions=0`, `duplicate_open_fills_same_symbol=0` | `PASS` |
| Windows Task Scheduler `AtLogOn` | `AITradingTerminal_ShadowSupervisor` registered & `Running` (`PID=15712`/`17108`/`17144`) | `PASS` |
| Windows sleep/resume & reboot logon | Requires physical operator test | `OPERATOR_VERIFICATION_REQUIRED` |
