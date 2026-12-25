"""Windowless Windows background launcher for the AI Autonomous Trading System.

Monitors whether MetaTrader 5 (terminal64.exe) is running:
- If MT5 is already running or opens later, starts FastAPI backend (port 8000)
  and Next.js frontend (port 3000) if not already running.
- Waits for backend health before connecting MT5 and opening the dashboard.
- Reconnects automatically if MT5 restarts or disconnects.
- Never kills unrelated Python, Node.js, or MT5 processes.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
FRONTEND_DIR = PROJECT_ROOT / "frontend"
LOG_DIR = PROJECT_ROOT / "logs"
CONFIG_PATH = Path(__file__).resolve().parent / "launcher_config.json"
PID_PATH = LOG_DIR / "mt5_launcher.pid"

CREATE_NO_WINDOW = 0x08000000
POLL_INTERVAL_SEC = 3.0


def setup_logger() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("mt5_auto_launcher")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(
            LOG_DIR / "mt5_launcher.log",
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    return logger


def load_config() -> dict[str, Any]:
    default_cfg: dict[str, Any] = {
        "project_root": str(PROJECT_ROOT),
        "backend_url": "http://127.0.0.1:8000",
        "frontend_url": "http://127.0.0.1:3000",
        "mt5_process_name": "terminal64.exe",
        "mt5_terminal_path": r"C:\Program Files\MetaTrader 5\terminal64.exe",
        "auto_open_browser": True,
        "poll_interval_sec": POLL_INTERVAL_SEC,
    }
    if CONFIG_PATH.exists():
        try:
            loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                default_cfg.update(loaded)
        except Exception:
            pass
    return default_cfg


def acquire_single_instance_mutex(name: str = "Global\\AITradingSystemMT5Launcher") -> Any:
    """Ensure only one launcher instance runs at a time on Windows."""
    kernel32 = ctypes.windll.kernel32
    mutex = kernel32.CreateMutexW(None, False, name)
    last_err = kernel32.GetLastError()
    ERROR_ALREADY_EXISTS = 183
    if last_err == ERROR_ALREADY_EXISTS:
        return None
    return mutex


def is_port_open(host: str, port: int, timeout: float = 0.8) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def http_json(url: str, method: str = "GET", timeout: float = 3.0) -> tuple[int, dict[str, Any] | None]:
    req = urllib.request.Request(url, method=method)
    if method == "POST":
        req.data = b""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except Exception:
        return 0, None


def detect_running_mt5(process_name: str = "terminal64.exe") -> tuple[int | None, str | None]:
    """Return (pid, exe_path) if MT5 terminal is running, else (None, None)."""
    cmd = [
        "powershell",
        "-NoProfile",
        "-WindowStyle",
        "Hidden",
        "-Command",
        (
            f"$p = Get-Process -Name '{process_name.replace('.exe', '')}' "
            "-ErrorAction SilentlyContinue | Select-Object -First 1 Id, Path; "
            "if ($p) { Write-Output \"$($p.Id)|$($p.Path)\" }"
        ),
    ]
    try:
        out = subprocess.check_output(
            cmd,
            creationflags=CREATE_NO_WINDOW,
            text=True,
            timeout=5,
        ).strip()
        if out and "|" in out:
            pid_str, exe_path = out.split("|", 1)
            return int(pid_str), exe_path.strip() or None
    except Exception:
        pass
    return None, None


class ManagedLauncher:
    def __init__(self, cfg: dict[str, Any], logger: logging.Logger, no_browser: bool = False) -> None:
        self.cfg = cfg
        self.logger = logger
        self.no_browser = no_browser
        self.backend_proc: subprocess.Popen[Any] | None = None
        self.frontend_proc: subprocess.Popen[Any] | None = None
        self.browser_opened = False
        self.last_mt5_pid: int | None = None
        self.running = True

    def stop_managed_children(self) -> None:
        for name, proc in [("frontend", self.frontend_proc), ("backend", self.backend_proc)]:
            if proc is not None and proc.poll() is None:
                self.logger.info("Stopping managed %s process (PID %s)", name, proc.pid)
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass

    def ensure_backend(self) -> bool:
        backend_url = str(self.cfg["backend_url"]).rstrip("/")
        code, _ = http_json(f"{backend_url}/api/v1/system/status", timeout=2.0)
        if code == 200:
            return True

        if not is_port_open("127.0.0.1", 8000):
            venv_python = BACKEND_DIR / ".venv" / "Scripts" / "pythonw.exe"
            if not venv_python.exists():
                venv_python = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
            if not venv_python.exists():
                self.logger.error("Backend Python interpreter not found in %s", BACKEND_DIR)
                return False

            if self.backend_proc is None or self.backend_proc.poll() is not None:
                log_file = open(LOG_DIR / "backend_launcher.log", "a", encoding="utf-8")
                self.logger.info("Starting FastAPI backend via %s", venv_python)
                self.backend_proc = subprocess.Popen(
                    [
                        str(venv_python),
                        "-m",
                        "uvicorn",
                        "app.main:app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        "8000",
                    ],
                    cwd=str(BACKEND_DIR),
                    stdout=log_file,
                    stderr=log_file,
                    creationflags=CREATE_NO_WINDOW,
                )

        # Wait up to 90 seconds for backend health (M11 model load can take ~40-60s cold)
        for _ in range(90):
            if not self.running:
                return False
            if self.backend_proc is not None and self.backend_proc.poll() is not None:
                self.logger.error("FastAPI backend process exited prematurely (code=%s).", self.backend_proc.returncode)
                return False
            code, _ = http_json(f"{backend_url}/api/v1/system/status", timeout=2.0)
            if code == 200:
                self.logger.info("FastAPI backend is healthy on %s", backend_url)
                return True
            time.sleep(1.0)

        self.logger.error("Timed out waiting for FastAPI backend health.")
        return False

    def ensure_frontend(self) -> bool:
        if is_port_open("127.0.0.1", 3000):
            return True

        if self.frontend_proc is None or self.frontend_proc.poll() is not None:
            npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
            next_dir = FRONTEND_DIR / ".next"
            script = "start" if next_dir.exists() else "dev"
            args = (
                [npm_cmd, "run", "start", "--", "-H", "127.0.0.1", "-p", "3000"]
                if script == "start"
                else [npm_cmd, "run", "dev", "--", "-H", "127.0.0.1", "-p", "3000"]
            )
            log_file = open(LOG_DIR / "frontend_launcher.log", "a", encoding="utf-8")
            self.logger.info("Starting Next.js frontend (%s) on 127.0.0.1:3000", script)
            self.frontend_proc = subprocess.Popen(
                args,
                cwd=str(FRONTEND_DIR),
                stdout=log_file,
                stderr=log_file,
                creationflags=CREATE_NO_WINDOW,
            )

        for _ in range(30):
            if not self.running:
                return False
            if is_port_open("127.0.0.1", 3000):
                self.logger.info("Next.js frontend is ready on %s", self.cfg["frontend_url"])
                return True
            time.sleep(1.0)

        self.logger.error("Timed out waiting for Next.js frontend on port 3000.")
        return False

    def ensure_mt5_connected(self) -> bool:
        backend_url = str(self.cfg["backend_url"]).rstrip("/")
        code, data = http_json(f"{backend_url}/api/v1/mt5/status", timeout=3.0)
        if code == 200 and data and (data.get("status") == "connected" or data.get("connected")):
            return True

        self.logger.info("Connecting Python MT5 bridge to running terminal...")
        code, res = http_json(f"{backend_url}/api/v1/mt5/connect", method="POST", timeout=8.0)
        if code == 200 and res and res.get("connected"):
            self.logger.info("MT5 Python bridge connected successfully.")
            return True

        err_msg = (res or {}).get("last_error") if isinstance(res, dict) else f"HTTP {code}"
        self.logger.warning(
            "MT5 connection not ready (%s). If MT5 is not logged in, please log in inside MetaTrader 5.",
            err_msg,
        )
        return False

    def open_dashboard_once(self) -> None:
        if self.no_browser or self.browser_opened or not self.cfg.get("auto_open_browser", True):
            return
        url = str(self.cfg["frontend_url"]).rstrip("/")
        self.logger.info("Opening dashboard in default browser: %s", url)
        webbrowser.open(url, new=2)
        self.browser_opened = True

    def run_cycle(self) -> None:
        mt5_pid, mt5_path = detect_running_mt5(str(self.cfg.get("mt5_process_name", "terminal64.exe")))
        if mt5_pid is None:
            if self.last_mt5_pid is not None:
                self.logger.info("MT5 terminal (PID %s) closed. Monitoring for restart...", self.last_mt5_pid)
                self.last_mt5_pid = None
            return

        if self.last_mt5_pid != mt5_pid:
            self.logger.info("Detected MT5 terminal PID=%s Path=%s", mt5_pid, mt5_path)
            self.last_mt5_pid = mt5_pid

        if not self.ensure_backend():
            return
        if not self.ensure_frontend():
            return
        self.ensure_mt5_connected()
        self.open_dashboard_once()

    def run_forever(self) -> None:
        PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
        self.logger.info("MT5 Auto Launcher started (PID=%s)", os.getpid())
        poll_sec = float(self.cfg.get("poll_interval_sec", POLL_INTERVAL_SEC))
        try:
            while self.running:
                try:
                    self.run_cycle()
                except Exception as exc:
                    self.logger.exception("Launcher cycle error: %s", exc)
                time.sleep(poll_sec)
        finally:
            self.stop_managed_children()
            if PID_PATH.exists():
                try:
                    PID_PATH.unlink()
                except Exception:
                    pass
            self.logger.info("MT5 Auto Launcher exited.")


def main() -> int:
    parser = argparse.ArgumentParser(description="MT5 Auto Launcher")
    parser.add_argument("--once", action="store_true", help="Run a single check/start cycle and exit")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser tab")
    args = parser.parse_args()

    logger = setup_logger()
    cfg = load_config()

    if args.once:
        launcher = ManagedLauncher(cfg, logger, no_browser=args.no_browser)
        launcher.run_cycle()
        return 0

    mutex = acquire_single_instance_mutex()
    if mutex is None:
        logger.info("Another MT5 Auto Launcher instance is already running; exiting.")
        return 0

    launcher = ManagedLauncher(cfg, logger, no_browser=args.no_browser)

    def _handle_sig(_signum: int, _frame: Any) -> None:
        launcher.running = False

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)
    launcher.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
