"""Windows-Independent Persistent Supervisor for shadow_live_worker.py.

Survives launching terminal closing, prevents duplicate supervisors/workers,
cleans stale PID files, applies bounded restart backoff, and logs cleanly.
Strictly DATA_ONLY: zero exchange orders, zero broker access.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(r"E:\AI tool for tr")
PY_EXE = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
WORKER_SCRIPT = ROOT / "scripts" / "shadow_live_worker.py"
SUP_PID_FILE = ROOT / "data" / "shadow_supervisor.pid"
WORKER_PID_FILE = ROOT / "data" / "shadow_live_worker.pid"
LOG_DIR = ROOT / "data" / "logs"
SUP_LOG = LOG_DIR / "shadow_supervisor.log"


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

            proc = subprocess.Popen(
                [str(PY_EXE), str(WORKER_SCRIPT), "--interval-sec", "300"],
                cwd=str(ROOT),
                env=env,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            restart_count += 1
            _log(f"WORKER_SPAWNED worker_pid={proc.pid} restart_count={restart_count}")
            start_t = time.monotonic()
            rc = proc.wait()
            ran_sec = round(time.monotonic() - start_t, 2)
            _log(f"WORKER_EXITED worker_pid={proc.pid} rc={rc} ran_sec={ran_sec}")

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
