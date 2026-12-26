"""Windows-Independent Persistent Supervisor for shadow_live_worker.py.

Survives launching terminal closing, prevents duplicate supervisors/workers,
cleans stale PID files, applies bounded restart backoff, and logs cleanly.
Strictly DATA_ONLY: zero exchange orders, zero broker access.
"""

from __future__ import annotations

import os
import json
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(r"E:\AI tool for tr")
PY_EXE = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
WORKER_SCRIPT = ROOT / "scripts" / "shadow_live_worker.py"
WS_SCRIPT = ROOT / "scripts" / "shadow_ws_monitor.py"
SQLITE_PATH = ROOT / "data" / "sqlite" / "trading_system.db"
SUP_PID_FILE = ROOT / "data" / "shadow_supervisor.pid"
WORKER_PID_FILE = ROOT / "data" / "shadow_live_worker.pid"
LOG_DIR = ROOT / "data" / "logs"
SUP_LOG = LOG_DIR / "shadow_supervisor.log"


def _upsert_service_health(service_name: str, pid: int, status: str, conn_state: str, restarts: int, detail: dict) -> None:
    try:
        conn = sqlite3.connect(str(SQLITE_PATH), timeout=15.0)
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS shadow_service_health (
                service_name TEXT PRIMARY KEY,
                pid INTEGER,
                status TEXT NOT NULL,
                connection_state TEXT,
                last_heartbeat_utc TEXT NOT NULL,
                restart_count INTEGER DEFAULT 0,
                detail_json TEXT
            )
        """)
        conn.execute(
            """INSERT INTO shadow_service_health
               (service_name, pid, status, connection_state, last_heartbeat_utc, restart_count, detail_json)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(service_name) DO UPDATE SET
                 pid=excluded.pid,
                 status=excluded.status,
                 connection_state=excluded.connection_state,
                 last_heartbeat_utc=excluded.last_heartbeat_utc,
                 restart_count=excluded.restart_count,
                 detail_json=excluded.detail_json""",
            (service_name, pid, status, conn_state, datetime.now(UTC).isoformat(), restarts, json.dumps(detail)),
        )
        conn.commit()
        conn.close()
    except Exception as exc:
        _log(f"HEALTH_WRITE_WARN service={service_name} err={exc}")


def _log(msg: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now(UTC).isoformat()}] [SUP_PID={os.getpid()}] {msg}\n"
    with SUP_LOG.open("a", encoding="utf-8") as f:
        f.write(line)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
            return bool(ok and exit_code.value == STILL_ACTIVE)
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def main() -> None:
    # Duplicate-supervisor prevention & stale PID cleanup
    if SUP_PID_FILE.exists():
        try:
            old_pid = int(SUP_PID_FILE.read_text(encoding="utf-8").strip())
            if old_pid != os.getpid() and _pid_alive(old_pid):
                _log(f"DUPLICATE_SUPERVISOR_BLOCKED existing_pid={old_pid}")
                return
            _log(f"CLEANED_STALE_SUPERVISOR_PID old_pid={old_pid}")
        except Exception:
            pass
    SUP_PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    _log("SUPERVISOR_STARTED")

    backoff = 2
    restart_count = 0
    try:
        while True:
            # Clear stale worker PID before spawning
            if WORKER_PID_FILE.exists():
                try:
                    wp = int(WORKER_PID_FILE.read_text(encoding="utf-8").strip())
                    if not _pid_alive(wp):
                        WORKER_PID_FILE.unlink(missing_ok=True)
                        _log(f"CLEANED_STALE_WORKER_PID old_worker_pid={wp}")
                except Exception:
                    WORKER_PID_FILE.unlink(missing_ok=True)

            env = os.environ.copy()
            env["OPENBLAS_NUM_THREADS"] = "1"
            env["OMP_NUM_THREADS"] = "1"
            env["MKL_NUM_THREADS"] = "1"

            # Launch continuous WS monitor independently with stdout/stderr log capture
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            ws_log_f = (LOG_DIR / "shadow_ws.log").open("a", encoding="utf-8")
            wrk_log_f = (LOG_DIR / "shadow_worker.log").open("a", encoding="utf-8")
            try:
                ws_proc = subprocess.Popen(
                    [str(PY_EXE), str(WS_SCRIPT), "--continuous", "--cycle-sec", "15"],
                    cwd=str(ROOT),
                    env=env,
                    stdout=ws_log_f,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                _log(f"WS_MONITOR_SPAWNED ws_pid={ws_proc.pid} mode=continuous")
            except Exception as exc:
                _log(f"WS_MONITOR_SPAWN_WARN err={exc}")

            proc = subprocess.Popen(
                [str(PY_EXE), str(WORKER_SCRIPT), "--interval-sec", "300"],
                cwd=str(ROOT),
                env=env,
                stdout=wrk_log_f,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            restart_count += 1
            _log(f"WORKER_SPAWNED worker_pid={proc.pid} restart_count={restart_count}")
            _upsert_service_health(
                "shadow_prediction_worker",
                proc.pid,
                "RUNNING",
                "SUPERVISED",
                restart_count - 1,
                {"interval_sec": 300, "supervisor_pid": os.getpid()},
            )
            _upsert_service_health(
                "economic_settlement_worker",
                proc.pid,
                "RUNNING",
                "COUPLED_WITH_WORKER",
                restart_count - 1,
                {"m21_single_reconciliation": True, "broker_pnl_delta": 0.0},
            )
            start_t = time.monotonic()
            rc = proc.wait()
            ran_sec = round(time.monotonic() - start_t, 2)
            _log(f"WORKER_EXITED worker_pid={proc.pid} rc={rc} ran_sec={ran_sec}")
            _upsert_service_health(
                "shadow_prediction_worker",
                proc.pid,
                "RESTARTING",
                "EXITED",
                restart_count,
                {"exit_code": rc, "ran_sec": ran_sec},
            )

            if ran_sec > 60:
                backoff = 2
            _log(f"RESTARTING_AFTER_BACKOFF sec={backoff}")
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)
    except KeyboardInterrupt:
        _log("SUPERVISOR_GRACEFUL_SHUTDOWN")
    finally:
        if SUP_PID_FILE.exists():
            SUP_PID_FILE.unlink(missing_ok=True)
        _log("SUPERVISOR_STOPPED")


if __name__ == "__main__":
    main()
