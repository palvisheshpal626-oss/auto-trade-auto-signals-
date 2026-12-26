"""Read-Only Database-Backed Live SHADOW Performance Dashboard API (Section 18)."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from app.core.live_shadow_campaigns import SAFETY_LOCK

router = APIRouter(prefix="/shadow-live", tags=["shadow-live-dashboard"])
_SQLITE_PATH = Path(__file__).resolve().parents[3] / "data" / "sqlite" / "trading_system.db"

_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SEC = 2.0


def _cache_get(key: str, ttl: float = _CACHE_TTL_SEC) -> dict[str, Any] | None:
    hit = _CACHE.get(key)
    if hit is not None and (time.monotonic() - hit[0]) < ttl:
        return hit[1]
    return None


def _cache_set(key: str, val: dict[str, Any]) -> dict[str, Any]:
    _CACHE[key] = (time.monotonic(), val)
    return val


def _ro_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{_SQLITE_PATH}?mode=ro", uri=True, timeout=5.0)
    conn.execute("PRAGMA busy_timeout=5000")
    conn.row_factory = sqlite3.Row
    return conn


@router.get("/status")
def get_shadow_live_status() -> dict:
    cached = _cache_get("status")
    if cached is not None:
        return cached
    conn = _ro_conn()
    try:
        hb = conn.execute(
            "SELECT heartbeat_id, worker_name, pid, cycle_number, status, recorded_at_utc "
            "FROM shadow_worker_heartbeats ORDER BY heartbeat_id DESC LIMIT 1"
        ).fetchone()
        n_camp = conn.execute("SELECT COUNT(*) FROM shadow_challenger_campaigns").fetchone()[0]
        n_acct = conn.execute("SELECT COUNT(*) FROM shadow_virtual_accounts").fetchone()[0]
        n_pred = conn.execute("SELECT COUNT(*) FROM shadow_live_predictions").fetchone()[0]
        n_pend = conn.execute(
            "SELECT COUNT(*) FROM shadow_live_predictions WHERE outcome_status='PENDING_MATURITY'"
        ).fetchone()[0]
    finally:
        conn.close()
    return _cache_set("status", {
        "worker_latest_heartbeat": dict(hb) if hb else None,
        "campaigns_count": n_camp,
        "virtual_accounts_count": n_acct,
        "unique_predictions_count": n_pred,
        "pending_maturity_count": n_pend,
        "manual_signal_status": "MANUAL_SIGNAL_NOT_READY",
        "safety_lock": SAFETY_LOCK,
    })


@router.get("/campaigns")
def get_shadow_live_campaigns() -> dict:
    conn = _ro_conn()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM shadow_challenger_campaigns ORDER BY campaign_id").fetchall()]
    finally:
        conn.close()
    return {"total": len(rows), "campaigns": rows}


@router.get("/accounts")
def get_shadow_live_accounts() -> dict:
    conn = _ro_conn()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM shadow_virtual_accounts ORDER BY initial_capital_usdt").fetchall()]
    finally:
        conn.close()
    return {"total": len(rows), "accounts": rows}


@router.get("/predictions")
def get_shadow_live_predictions() -> dict:
    conn = _ro_conn()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM shadow_live_predictions ORDER BY predicted_at_utc DESC LIMIT 100").fetchall()]
    finally:
        conn.close()
    return {"total": len(rows), "predictions": rows}


@router.get("/services")
def get_shadow_live_services() -> dict:
    conn = _ro_conn()
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "shadow_service_health" not in tables:
            return {"total": 0, "services": []}
        rows = [dict(r) for r in conn.execute("SELECT * FROM shadow_service_health ORDER BY service_name").fetchall()]
    finally:
        conn.close()
    return {"total": len(rows), "services": rows}


@router.get("/positions")
def get_shadow_live_positions() -> dict:
    conn = _ro_conn()
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "shadow_paper_positions" not in tables:
            return {"total": 0, "positions": [], "reservations": []}
        pos = [dict(r) for r in conn.execute("SELECT * FROM shadow_paper_positions ORDER BY created_at_utc DESC").fetchall()]
        rsv = (
            [dict(r) for r in conn.execute("SELECT * FROM shadow_paper_risk_reservations ORDER BY created_at_utc DESC").fetchall()]
            if "shadow_paper_risk_reservations" in tables else []
        )
    finally:
        conn.close()
    return {"total": len(pos), "positions": pos, "reservations": rsv}


@router.get("/ws-status")
def get_shadow_ws_status() -> dict:
    cached = _cache_get("ws-status")
    if cached is not None:
        return cached
    conn = _ro_conn()
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "shadow_ws_status" not in tables:
            return _cache_set("ws-status", {"latest": None})
        row = conn.execute("SELECT * FROM shadow_ws_status ORDER BY rowid DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    return _cache_set("ws-status", {"latest": dict(row) if row else None})


@router.get("/l2-depth")
def get_shadow_l2_depth() -> dict:
    """Read-only summary of real synchronized L2 depth Zstd Parquet archives."""
    cached = _cache_get("l2-depth", ttl=10.0)
    if cached is not None:
        return cached
    import glob
    import duckdb

    l2_dir = Path(__file__).resolve().parents[3] / "data" / "archives" / "l2_depth"
    files = sorted(glob.glob(str(l2_dir / "*.parquet")))
    if not files:
        return _cache_set("l2-depth", {"files_count": 0, "total_rows": 0, "is_synchronized_l2": False, "symbols": []})
    con = duckdb.connect()
    try:
        rows = con.execute(
            "SELECT symbol, COUNT(*) AS rows, "
            "AVG(spread_bps) AS avg_spread_bps, "
            "AVG(imb_l5) AS avg_imb_l5, "
            "AVG(imb_l20) AS avg_imb_l20, "
            "SUM(gap_count) AS total_gaps, "
            "MAX(exchange_ts_ms) AS latest_ts_ms "
            "FROM read_parquet(?) GROUP BY symbol ORDER BY symbol",
            [files],
        ).fetchall()
    finally:
        con.close()
    cols = ["symbol", "rows", "avg_spread_bps", "avg_imb_l5", "avg_imb_l20", "total_gaps", "latest_ts_ms"]
    syms = [dict(zip(cols, r)) for r in rows]
    return _cache_set("l2-depth", {
        "files_count": len(files),
        "total_rows": sum(int(s["rows"]) for s in syms),
        "is_synchronized_l2": True,
        "symbols": syms,
        "note": "Initial synchronized L2 capture; 15m-7d continuous checkpoints pending real elapsed time.",
    })


@router.get("/stage-a")
def get_shadow_stage_a_summary() -> dict:
    """Read-only summary of continuous Stage A full-universe quotes (separate from Stage B)."""
    cached = _cache_get("stage-a", ttl=3.0)
    if cached is not None:
        return cached
    conn = _ro_conn()
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "cf_stage_a_quotes" not in tables:
            return _cache_set("stage-a", {"total_quotes": 0, "fresh_60s": 0, "stale_60s": 0, "liquid_ge_10m": 0, "updated_at_utc": None})
        row = conn.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN ABS(recv_ts_ms - exchange_quote_ts_ms) <= 60000 THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN quote_volume_24h >= 10000000 THEN 1 ELSE 0 END), "
            "MAX(updated_at_utc) FROM cf_stage_a_quotes"
        ).fetchone()
    finally:
        conn.close()
    total = int(row[0] or 0)
    fresh = int(row[1] or 0)
    return _cache_set("stage-a", {
        "total_quotes": total,
        "fresh_60s": fresh,
        "stale_60s": total - fresh,
        "fresh_pct": round((fresh / total) * 100.0, 2) if total > 0 else 0.0,
        "liquid_ge_10m": int(row[2] or 0),
        "updated_at_utc": row[3],
        "note": "Quote freshness only; Stage B deep technical analysis timestamps are tracked separately.",
    })


@router.get("/research-envs")
def get_research_envs() -> dict:
    """Live status of isolated CPython 3.11.17 quantitative research environments."""
    from app.crypto_futures.research_env_router import OP_ENV_ALLOWLIST, ROUTER_VERSION, ResearchEnvRouter

    router = ResearchEnvRouter()
    return {
        "router_version": ROUTER_VERSION,
        "envs": router.available_envs(),
        "allowlisted_ops": sorted(OP_ENV_ALLOWLIST.keys()),
    }
