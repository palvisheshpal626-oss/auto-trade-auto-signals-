"""Versioned, typed subprocess bridge: Python 3.13 backend -> isolated Python 3.11 quant env.

Guarantees:
- Never blocks or crashes the live market-data loop (strict timeout + safe fallback).
- Zero arbitrary code execution (fixed allowlist of worker ops: health, portfolio_hrp, ruptures_changepoint).
- Explicit runtime & bridge versioning in every response.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

BRIDGE_VERSION = "1.0.0"
import os

_ENV_ROOT = Path(__file__).resolve().parents[3] / "research_envs"
DEFAULT_PY311 = Path(os.getenv("QUANT_PYTHON", _ENV_ROOT / "fincept/Scripts/python.exe"))
DEFAULT_WORKER = Path(os.getenv("QUANT_WORKER", _ENV_ROOT / "quant_worker.py"))


class Py311QuantBridge:
    """Safe local IPC client for isolated Python 3.11 quantitative libraries."""

    def __init__(
        self,
        *,
        python_exe: Path = DEFAULT_PY311,
        worker_script: Path = DEFAULT_WORKER,
        default_timeout_sec: float = 20.0,
    ) -> None:
        self.python_exe = Path(python_exe)
        self.worker_script = Path(worker_script)
        self.default_timeout_sec = float(default_timeout_sec)

    def _invoke(self, op: str, payload: dict[str, Any] | None = None, *, timeout_sec: float | None = None) -> dict[str, Any]:
        if not self.python_exe.exists() or not self.worker_script.exists():
            return {
                "ok": False,
                "bridge_version": BRIDGE_VERSION,
                "fallback": True,
                "error": "PY311_ENV_OR_WORKER_MISSING",
            }
        to = float(timeout_sec if timeout_sec is not None else self.default_timeout_sec)
        body = json.dumps({"op": op, "payload": payload or {}})
        try:
            proc = subprocess.run(
                [str(self.python_exe), str(self.worker_script)],
                input=body,
                capture_output=True,
                text=True,
                timeout=to,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "bridge_version": BRIDGE_VERSION,
                "fallback": True,
                "error": f"TIMEOUT_AFTER_{to}S",
            }
        except Exception as exc:
            return {
                "ok": False,
                "bridge_version": BRIDGE_VERSION,
                "fallback": True,
                "error": f"SUBPROCESS_ERROR:{type(exc).__name__}:{str(exc)[:160]}",
            }

        raw = (proc.stdout or "").strip()
        if not raw:
            return {
                "ok": False,
                "bridge_version": BRIDGE_VERSION,
                "fallback": True,
                "error": f"EMPTY_STDOUT_RC_{proc.returncode}:{(proc.stderr or '')[:160]}",
            }
        try:
            data = json.loads(raw)
        except Exception:
            return {
                "ok": False,
                "bridge_version": BRIDGE_VERSION,
                "fallback": True,
                "error": f"INVALID_JSON:{raw[:160]}",
            }
        data["bridge_version"] = BRIDGE_VERSION
        data["fallback"] = not bool(data.get("ok"))
        return data

    def health_check(self, *, timeout_sec: float = 15.0) -> dict[str, Any]:
        return self._invoke("health", {}, timeout_sec=timeout_sec)

    def portfolio_hrp(
        self,
        returns_by_symbol: dict[str, list[float]],
        *,
        frequency: int = 8760,
        timeout_sec: float = 25.0,
    ) -> dict[str, Any]:
        return self._invoke(
            "portfolio_hrp",
            {"returns": returns_by_symbol, "frequency": int(frequency)},
            timeout_sec=timeout_sec,
        )

    def causal_changepoint(
        self,
        trailing_returns: list[float],
        *,
        min_size: int = 24,
        penalty: float = 5.0,
        timeout_sec: float = 20.0,
    ) -> dict[str, Any]:
        return self._invoke(
            "ruptures_changepoint",
            {"returns": trailing_returns, "min_size": int(min_size), "penalty": float(penalty)},
            timeout_sec=timeout_sec,
        )
