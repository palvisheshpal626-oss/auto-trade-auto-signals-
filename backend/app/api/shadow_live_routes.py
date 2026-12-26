"""Read-Only Database-Backed Live SHADOW Performance Dashboard API (Section 18)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import APIRouter

from app.core.live_shadow_campaigns import SAFETY_LOCK

router = APIRouter(prefix="/shadow-live", tags=["shadow-live-dashboard"])
_SQLITE_PATH = Path(__file__).resolve().parents[3] / "data" / "sqlite" / "trading_system.db"


def _ro_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{_SQLITE_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


@router.get("/status")
def get_shadow_live_status() -> dict:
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
    return {
        "worker_latest_heartbeat": dict(hb) if hb else None,
        "campaigns_count": n_camp,
        "virtual_accounts_count": n_acct,
        "unique_predictions_count": n_pred,
        "pending_maturity_count": n_pend,
        "manual_signal_status": "MANUAL_SIGNAL_NOT_READY",
        "safety_lock": SAFETY_LOCK,
    }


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
    conn = _ro_conn()
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "shadow_ws_status" not in tables:
            return {"latest": None}
        row = conn.execute("SELECT * FROM shadow_ws_status ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    return {"latest": dict(row) if row else None}
