"""Production-safe multi-environment research router (JSON stdin -> JSON stdout).

Routes typed, allowlisted quantitative research operations to isolated CPython 3.11.17
environments via subprocesses without importing heavy libraries into FastAPI.

Guarantees:
- Strict allowlist of (env_key, op) pairs; zero arbitrary code execution.
- Bounded timeout, explicit environment/bridge versioning, safe fallback on errors.
- Automatic process cleanup (subprocess.run with timeout kills on expiry in Python 3.11+).
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROUTER_VERSION = "1.0.0"
REPO_ROOT = Path(r"E:\AI tool for tr")
WORKER_SCRIPT = REPO_ROOT / "research_envs" / "router_worker.py"

ENV_PYTHON_PATHS: dict[str, Path] = {
    "fincept": REPO_ROOT / "research_envs" / "fincept" / "Scripts" / "python.exe",
    "quant": REPO_ROOT / "research_envs" / "py311_quant" / "Scripts" / "python.exe",
    "qlib": REPO_ROOT / "research_envs" / "py311_qlib" / "Scripts" / "python.exe",
    "exec": REPO_ROOT / "research_envs" / "py311_exec" / "Scripts" / "python.exe",
    "hft": REPO_ROOT / "research_envs" / "py311_hft" / "Scripts" / "python.exe",
}

OP_ENV_ALLOWLIST: dict[str, str] = {
    # fincept env
    "fincept_health": "fincept",
    # py311_quant env (VectorBT, PySR+Julia, Trafilatura, Htmldate)
    "quant_health": "quant",
    "vectorbt_signal_backtest": "quant",
    "pysr_eval_formula": "quant",
    # py311_qlib env (Qlib, LightGBM, MLflow)
    "qlib_health": "qlib",
    "qlib_rank_eval": "qlib",
    # py311_exec env (NautilusTrader)
    "exec_health": "exec",
    "nautilus_bar_replay": "exec",
    # py311_hft env (HftBacktest)
    "hft_health": "hft",
}


@dataclass(frozen=True)
class ResearchJobResult:
    ok: bool
    op: str
    env_key: str
    router_version: str
    data: dict[str, Any]
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "op": self.op,
            "env_key": self.env_key,
            "router_version": self.router_version,
            "data": self.data,
            "error": self.error,
        }


class ResearchEnvRouter:
    """Dispatches allowlisted quant research jobs to isolated Python 3.11 venvs."""

    def __init__(
        self,
        *,
        env_paths: dict[str, Path] | None = None,
        worker_script: Path = WORKER_SCRIPT,
        default_timeout_sec: float = 60.0,
    ) -> None:
        self.env_paths = dict(env_paths or ENV_PYTHON_PATHS)
        self.worker_script = Path(worker_script)
        self.default_timeout_sec = float(default_timeout_sec)

    def available_envs(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for key, path in self.env_paths.items():
            out[key] = {"python_exe": str(path), "exists": path.exists()}
        return out

    def run_op(
        self,
        op: str,
        payload: dict[str, Any] | None = None,
        *,
        timeout_sec: float | None = None,
    ) -> ResearchJobResult:
        env_key = OP_ENV_ALLOWLIST.get(op)
        if env_key is None:
            return ResearchJobResult(
                ok=False, op=op, env_key="unknown", router_version=ROUTER_VERSION,
                data={}, error=f"OP_NOT_ALLOWLISTED:{op}",
            )
        py_exe = self.env_paths.get(env_key)
        if py_exe is None or not py_exe.exists() or not self.worker_script.exists():
            return ResearchJobResult(
                ok=False, op=op, env_key=env_key, router_version=ROUTER_VERSION,
                data={}, error=f"ENV_OR_WORKER_MISSING:{env_key}",
            )

        to = float(timeout_sec if timeout_sec is not None else self.default_timeout_sec)
        body = json.dumps({"op": op, "payload": payload or {}})
        try:
            proc = subprocess.run(
                [str(py_exe), str(self.worker_script)],
                input=body,
                capture_output=True,
                text=True,
                timeout=to,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ResearchJobResult(
                ok=False, op=op, env_key=env_key, router_version=ROUTER_VERSION,
                data={}, error=f"TIMEOUT_AFTER_{to}S",
            )
        except Exception as exc:
            return ResearchJobResult(
                ok=False, op=op, env_key=env_key, router_version=ROUTER_VERSION,
                data={}, error=f"SUBPROCESS_ERROR:{type(exc).__name__}:{str(exc)[:180]}",
            )

        raw = (proc.stdout or "").strip()
        if not raw:
            return ResearchJobResult(
                ok=False, op=op, env_key=env_key, router_version=ROUTER_VERSION,
                data={}, error=f"EMPTY_STDOUT_RC_{proc.returncode}:{(proc.stderr or '')[:180]}",
            )
        # Take last non-empty JSON line in case a library emits warnings before JSON.
        json_line = raw.splitlines()[-1].strip()
        try:
            data = json.loads(json_line)
        except Exception:
            return ResearchJobResult(
                ok=False, op=op, env_key=env_key, router_version=ROUTER_VERSION,
                data={}, error=f"INVALID_JSON:{json_line[:180]}",
            )
        ok = bool(data.get("ok"))
        return ResearchJobResult(
            ok=ok,
            op=op,
            env_key=env_key,
            router_version=ROUTER_VERSION,
            data=data,
            error=None if ok else str(data.get("error") or "WORKER_REPORTED_FAILURE"),
        )
