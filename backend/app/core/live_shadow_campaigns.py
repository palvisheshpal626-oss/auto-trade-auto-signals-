"""Persistent Frozen SHADOW Challenger Campaigns & Isolated Live Paper Accounts.

Strictly read-only / SHADOW research only. Zero exchange orders, zero broker access.
Preserves all existing tables and historical records using CREATE TABLE IF NOT EXISTS.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

FROZEN_CHALLENGERS: tuple[dict[str, Any], ...] = (
    {
        "campaign_id": "C01",
        "name": "ETHUSDT H1 CatBoost",
        "symbol": "ETHUSDT",
        "timeframe": "H1",
        "hold_hours": 24,
        "model_family": "CatBoost",
        "direction_mode": "LONG_PROB_TOP20",
        "hist_auc": 0.5526,
        "hist_bss": 0.01208,
        "hist_top20_net_bps": 41.88,
        "status": "ACTIVE_EXPLORATORY_SHADOW",
    },
    {
        "campaign_id": "C02",
        "name": "ETHUSDT H1 LightGBM",
        "symbol": "ETHUSDT",
        "timeframe": "H1",
        "hold_hours": 24,
        "model_family": "LightGBM",
        "direction_mode": "LONG_PROB_TOP20",
        "hist_auc": 0.5508,
        "hist_bss": 0.01145,
        "hist_top20_net_bps": 40.29,
        "status": "ACTIVE_EXPLORATORY_SHADOW",
    },
    {
        "campaign_id": "C03",
        "name": "ETHUSDT D1 TREND_CONT_SHORT",
        "symbol": "ETHUSDT",
        "timeframe": "D1",
        "hold_hours": 168,
        "model_family": "RULE_SMA20_LT_SMA50",
        "direction_mode": "SHORT_ONLY",
        "hist_auc": None,
        "hist_bss": None,
        "hist_top20_net_bps": 191.86,
        "status": "ACTIVE_EXPLORATORY_SHADOW",
    },
    {
        "campaign_id": "C04",
        "name": "BTCUSDT D1 TREND_CONT_SHORT",
        "symbol": "BTCUSDT",
        "timeframe": "D1",
        "hold_hours": 168,
        "model_family": "RULE_SMA20_LT_SMA50",
        "direction_mode": "SHORT_ONLY",
        "hist_auc": None,
        "hist_bss": None,
        "hist_top20_net_bps": 165.37,
        "status": "ACTIVE_EXPLORATORY_SHADOW",
    },
    {
        "campaign_id": "C05",
        "name": "ETHUSDT H1 XGBoost",
        "symbol": "ETHUSDT",
        "timeframe": "H1",
        "hold_hours": 24,
        "model_family": "XGBoost",
        "direction_mode": "LONG_PROB_TOP20",
        "hist_auc": 0.5480,
        "hist_bss": 0.01081,
        "hist_top20_net_bps": 33.69,
        "status": "ACTIVE_EXPLORATORY_SHADOW",
    },
    {
        "campaign_id": "C06",
        "name": "ETHUSDT H1 LogisticRegression Baseline",
        "symbol": "ETHUSDT",
        "timeframe": "H1",
        "hold_hours": 24,
        "model_family": "LogReg",
        "direction_mode": "LONG_PROB_TOP20",
        "hist_auc": 0.5323,
        "hist_bss": 0.00253,
        "hist_top20_net_bps": 15.00,
        "status": "ACTIVE_EXPLORATORY_SHADOW",
    },
)

VIRTUAL_ACCOUNT_SIZES_USDT: tuple[float, ...] = (10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0)


def ensure_shadow_tables(conn: sqlite3.Connection) -> None:
    """Create persistent SHADOW tables idempotently without modifying existing tables."""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS shadow_challenger_campaigns (
            campaign_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            symbol TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            hold_hours INTEGER NOT NULL,
            model_family TEXT NOT NULL,
            direction_mode TEXT NOT NULL,
            config_hash TEXT NOT NULL,
            artifact_sha256 TEXT,
            hist_metrics_json TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS shadow_virtual_accounts (
            account_id TEXT PRIMARY KEY,
            initial_capital_usdt REAL NOT NULL,
            current_equity_usdt REAL NOT NULL,
            realized_pnl_usdt REAL NOT NULL DEFAULT 0.0,
            floating_pnl_usdt REAL NOT NULL DEFAULT 0.0,
            fees_paid_usdt REAL NOT NULL DEFAULT 0.0,
            funding_paid_usdt REAL NOT NULL DEFAULT 0.0,
            broker_pnl_delta REAL NOT NULL DEFAULT 0.0,
            mode TEXT NOT NULL DEFAULT 'LIVE_VIRTUAL_EXECUTION',
            updated_at_utc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS shadow_worker_heartbeats (
            heartbeat_id INTEGER PRIMARY KEY AUTOINCREMENT,
            worker_name TEXT NOT NULL,
            pid INTEGER NOT NULL,
            cycle_number INTEGER NOT NULL,
            status TEXT NOT NULL,
            detail_json TEXT,
            recorded_at_utc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS shadow_live_predictions (
            prediction_id TEXT PRIMARY KEY,
            campaign_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            candle_open_ms INTEGER NOT NULL,
            close_price REAL NOT NULL,
            raw_probability REAL,
            calibrated_probability REAL,
            research_direction TEXT NOT NULL,
            final_manual_signal TEXT NOT NULL,
            predicted_at_utc TEXT NOT NULL,
            outcome_due_ms INTEGER NOT NULL,
            outcome_status TEXT NOT NULL DEFAULT 'PENDING_MATURITY'
        );
    """)


def register_frozen_campaigns(conn: sqlite3.Connection, artifact_hashes: dict[str, str] | None = None) -> int:
    ensure_shadow_tables(conn)
    now = datetime.now(UTC).isoformat()
    hashes = artifact_hashes or {}
    inserted = 0
    for c in FROZEN_CHALLENGERS:
        cfg_hash = hashlib.sha256(json.dumps(c, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        cur = conn.execute(
            """INSERT OR IGNORE INTO shadow_challenger_campaigns
               (campaign_id, name, symbol, timeframe, hold_hours, model_family, direction_mode,
                config_hash, artifact_sha256, hist_metrics_json, status, created_at_utc)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                c["campaign_id"], c["name"], c["symbol"], c["timeframe"], c["hold_hours"],
                c["model_family"], c["direction_mode"], cfg_hash, hashes.get(c["campaign_id"]),
                json.dumps({"auc": c["hist_auc"], "bss": c["hist_bss"], "top20_net_bps": c["hist_top20_net_bps"]}),
                c["status"], now,
            ),
        )
        inserted += cur.rowcount
    conn.commit()
    return inserted


def init_virtual_accounts(conn: sqlite3.Connection) -> int:
    ensure_shadow_tables(conn)
    now = datetime.now(UTC).isoformat()
    inserted = 0
    for cap in VIRTUAL_ACCOUNT_SIZES_USDT:
        aid = f"virt-{int(cap)}usdt"
        cur = conn.execute(
            """INSERT OR IGNORE INTO shadow_virtual_accounts
               (account_id, initial_capital_usdt, current_equity_usdt, realized_pnl_usdt,
                floating_pnl_usdt, fees_paid_usdt, funding_paid_usdt, broker_pnl_delta, mode, updated_at_utc)
               VALUES (?, ?, ?, 0.0, 0.0, 0.0, 0.0, 0.0, 'LIVE_VIRTUAL_EXECUTION', ?)""",
            (aid, cap, cap, now),
        )
        inserted += cur.rowcount
    conn.commit()
    return inserted


def record_heartbeat(conn: sqlite3.Connection, worker_name: str, cycle_number: int, status: str, detail: dict[str, Any] | None = None) -> int:
    ensure_shadow_tables(conn)
    cur = conn.execute(
        """INSERT INTO shadow_worker_heartbeats
           (worker_name, pid, cycle_number, status, detail_json, recorded_at_utc)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (worker_name, os.getpid(), cycle_number, status, json.dumps(detail or {}), datetime.now(UTC).isoformat()),
    )
    conn.commit()
    return int(cur.lastrowid or 0)


def record_live_prediction(
    conn: sqlite3.Connection,
    *,
    campaign_id: str,
    symbol: str,
    timeframe: str,
    candle_open_ms: int,
    close_price: float,
    raw_probability: float | None,
    research_direction: str,
    hold_hours: int,
) -> bool:
    """Persist immutable pre-outcome exploratory SHADOW prediction; manual signal stays WAIT."""
    ensure_shadow_tables(conn)
    pid = hashlib.sha256(f"{campaign_id}|{symbol}|{timeframe}|{candle_open_ms}".encode("utf-8")).hexdigest()[:20]
    due_ms = candle_open_ms + hold_hours * 3_600_000
    cur = conn.execute(
        """INSERT OR IGNORE INTO shadow_live_predictions
           (prediction_id, campaign_id, symbol, timeframe, candle_open_ms, close_price,
            raw_probability, calibrated_probability, research_direction, final_manual_signal,
            predicted_at_utc, outcome_due_ms, outcome_status)
           VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, 'WAIT', ?, ?, 'PENDING_MATURITY')""",
        (
            f"shd-{pid}", campaign_id, symbol, timeframe, candle_open_ms, float(close_price),
            raw_probability, research_direction, datetime.now(UTC).isoformat(), due_ms,
        ),
    )
    conn.commit()
    return cur.rowcount > 0
