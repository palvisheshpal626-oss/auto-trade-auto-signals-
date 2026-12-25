"""Phase 26 Historical Data, Tick Intelligence, Dataset Registry & Market Replay Engine.

Version: cf-historical-replay-v26.0.0

Implements:
- Disk quota guard (`check_disk_quota` — blocks large downloads before filling E:)
- Safe archive member path validation (blocks zip-slip / path traversal)
- Explicit UTC timestamp unit normalization (seconds / ms / us)
- Order book sequence continuity & crossed-book validator
- Causal triple-barrier economic label generator (conservative SL-before-TP)
- Prefix-invariance causal feature verification helper
- Deterministic virtual `MarketReplayClock` (isolated from live brokers)
- Non-destructive SQLite registry (`cf_download_jobs`, `cf_dataset_manifests`, `cf_replay_sessions`)
- Grounded MOTI summary ("Hi Vishesh!")

Safety lock (non-overridable):
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = "DATA_ONLY"
- min_reward_risk = 1.80
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Callable

import numpy as np

REPLAY_ENGINE_VERSION = "cf-historical-replay-v26.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
}

HIST_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_download_jobs (
    job_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    symbol TEXT NOT NULL,
    data_type TEXT NOT NULL,
    timeframe TEXT,
    status TEXT NOT NULL,
    bytes_downloaded INTEGER NOT NULL DEFAULT 0,
    records_inserted INTEGER NOT NULL DEFAULT 0,
    checksum_sha256 TEXT,
    error_detail TEXT,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cf_dataset_manifests (
    dataset_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    feature_version TEXT NOT NULL,
    label_version TEXT NOT NULL,
    row_count INTEGER NOT NULL,
    inspection_status TEXT NOT NULL,
    purge_bars INTEGER NOT NULL,
    embargo_bars INTEGER NOT NULL,
    manifest_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cf_replay_sessions (
    session_id TEXT PRIMARY KEY,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    status TEXT NOT NULL,
    isolated_from_live INTEGER NOT NULL DEFAULT 1,
    initial_capital REAL NOT NULL,
    final_equity REAL,
    events_processed INTEGER NOT NULL DEFAULT 0,
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);
"""


def ensure_historical_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(HIST_SCHEMA_SQL)
    conn.commit()


def check_disk_quota(path: str | pathlib.Path, *, min_free_gb: float = 2.0, planned_download_gb: float = 0.0) -> dict[str, Any]:
    du = shutil.disk_usage(str(path))
    free_gb = du.free / (1024**3)
    remaining_after = free_gb - planned_download_gb
    allowed = remaining_after >= min_free_gb
    return {
        "allowed": allowed,
        "free_gb": round(free_gb, 2),
        "planned_download_gb": round(planned_download_gb, 2),
        "min_free_gb": min_free_gb,
        "status": "OK" if allowed else "PAUSED_LOW_DISK_QUOTA",
    }


def is_safe_archive_member(member_path: str) -> bool:
    """Reject absolute paths, Windows drive letters, and path-traversal segments."""
    if not member_path or "\x00" in member_path:
        return False
    norm = member_path.replace("\\", "/")
    if norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":"):
        return False
    parts = [p for p in norm.split("/") if p]
    return all(p != ".." for p in parts)


def normalize_timestamp_ms(value: int | float, *, unit: str) -> int:
    """Explicitly convert seconds/milliseconds/microseconds to integer UTC ms."""
    u = unit.lower().strip()
    if u in ("s", "sec", "seconds"):
        return int(round(float(value) * 1000.0))
    if u in ("ms", "msec", "milliseconds"):
        return int(round(float(value)))
    if u in ("us", "usec", "microseconds"):
        return int(round(float(value) / 1000.0))
    raise ValueError(f"Unsupported timestamp unit: {unit}")


def validate_order_book_update(
    *,
    prev_update_id: int,
    first_update_id: int,
    final_update_id: int,
    best_bid: float,
    best_ask: float,
    bid_qty: float,
    ask_qty: float,
) -> dict[str, Any]:
    """Validate depth continuity, non-crossed quotes, and positive quantities."""
    if final_update_id <= prev_update_id:
        return {"valid": False, "action": "DROP_DUPLICATE", "reason": "STALE_OR_DUPLICATE_UPDATE"}
    if first_update_id > prev_update_id + 1:
        return {"valid": False, "action": "RESYNC_SNAPSHOT", "reason": f"SEQUENCE_GAP ({prev_update_id} -> {first_update_id})"}
    if best_bid <= 0 or best_ask <= 0 or bid_qty < 0 or ask_qty < 0:
        return {"valid": False, "action": "QUARANTINE", "reason": "INVALID_PRICE_OR_QTY"}
    if best_bid >= best_ask:
        return {"valid": False, "action": "RESYNC_SNAPSHOT", "reason": "CROSSED_OR_LOCKED_BOOK"}
    return {"valid": True, "action": "APPLY", "next_update_id": final_update_id}


def triple_barrier_label(
    *,
    entry_price: float,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    entry_idx: int,
    direction: str,
    sl_dist: float,
    tp_dist: float,
    max_hold_bars: int = 48,
    cost_bps_rt: float = 14.0,
) -> dict[str, Any]:
    """Causal triple-barrier label with conservative SL-before-TP tie-break."""
    n = len(closes)
    if entry_idx >= n or entry_price <= 0 or sl_dist <= 0 or tp_dist <= 0:
        return {"label": None, "outcome": "INVALID", "net_r": None, "exit_idx": None}
    end_idx = min(entry_idx + max_hold_bars, n - 1)
    is_long = direction.upper() in ("LONG", "BUY")
    sl_px = (entry_price - sl_dist) if is_long else (entry_price + sl_dist)
    tp_px = (entry_price + tp_dist) if is_long else (entry_price - tp_dist)

    outcome = "TIME_EXIT"
    exit_idx = end_idx
    exit_px = float(closes[end_idx])
    for j in range(entry_idx, end_idx + 1):
        if is_long:
            if lows[j] <= sl_px:
                outcome, exit_idx, exit_px = "SL", j, sl_px
                break
            if highs[j] >= tp_px:
                outcome, exit_idx, exit_px = "TP", j, tp_px
                break
        else:
            if highs[j] >= sl_px:
                outcome, exit_idx, exit_px = "SL", j, sl_px
                break
            if lows[j] <= tp_px:
                outcome, exit_idx, exit_px = "TP", j, tp_px
                break

    gross_move = (exit_px - entry_price) if is_long else (entry_price - exit_px)
    gross_r = gross_move / sl_dist
    risk_bps = (sl_dist / entry_price) * 10000.0
    cost_r = cost_bps_rt / max(risk_bps, 1.0)
    net_r = gross_r - cost_r
    label = 1 if net_r > 0.0 else 0
    return {
        "label": label,
        "outcome": outcome,
        "gross_r": round(gross_r, 4),
        "cost_r": round(cost_r, 4),
        "net_r": round(net_r, 4),
        "exit_idx": exit_idx,
        "outcome_available_idx": exit_idx,
    }


def verify_prefix_invariance(
    series: np.ndarray,
    feature_fn: Callable[[np.ndarray], np.ndarray],
    *,
    prefix_len: int,
    tol: float = 1e-9,
) -> dict[str, Any]:
    """Confirm features at `0..prefix_len-1` do not change when future bars are appended."""
    if prefix_len <= 0 or prefix_len >= len(series):
        return {"invariant": False, "reason": "INVALID_PREFIX_LEN"}
    f_short = np.asarray(feature_fn(series[:prefix_len]), dtype=np.float64)
    f_full = np.asarray(feature_fn(series), dtype=np.float64)[:prefix_len]
    valid = np.isfinite(f_short) & np.isfinite(f_full)
    nan_mismatch = bool(np.any(np.isfinite(f_short) != np.isfinite(f_full)))
    max_diff = float(np.max(np.abs(f_short[valid] - f_full[valid]))) if np.any(valid) else 0.0
    ok = (not nan_mismatch) and (max_diff <= tol)
    return {
        "invariant": ok,
        "prefix_len": prefix_len,
        "full_len": len(series),
        "nan_mismatch": nan_mismatch,
        "max_abs_diff": round(max_diff, 12),
        "tolerance": tol,
    }


@dataclass
class MarketReplayClock:
    """Deterministic virtual clock isolated from wall-clock time and live brokers."""

    timestamps_ms: list[int]
    cursor: int = 0
    speed: float = 1.0
    paused: bool = False

    def current_ts_ms(self) -> int | None:
        if 0 <= self.cursor < len(self.timestamps_ms):
            return self.timestamps_ms[self.cursor]
        return None

    def step(self) -> int | None:
        if self.paused or self.cursor >= len(self.timestamps_ms):
            return None
        ts = self.timestamps_ms[self.cursor]
        self.cursor += 1
        return ts

    def reset(self, cursor: int = 0) -> None:
        self.cursor = max(0, min(int(cursor), len(self.timestamps_ms)))

    def progress_pct(self) -> float:
        if not self.timestamps_ms:
            return 100.0
        return round((self.cursor / len(self.timestamps_ms)) * 100.0, 2)


def record_dataset_manifest(
    conn: sqlite3.Connection,
    *,
    name: str,
    source_hash: str,
    feature_version: str,
    label_version: str,
    row_count: int,
    inspection_status: str = "PREVIOUSLY_INSPECTED",
    purge_bars: int = 48,
    embargo_bars: int = 24,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ensure_historical_schema(conn)
    did = f"ds-{hashlib.sha256(f'{name}|{source_hash}|{feature_version}|{label_version}'.encode()).hexdigest()[:12]}"
    now_utc = datetime.now(UTC).isoformat()
    manifest = {
        "dataset_id": did,
        "name": name,
        "source_hash": source_hash,
        "feature_version": feature_version,
        "label_version": label_version,
        "row_count": row_count,
        "inspection_status": inspection_status,
        "purge_bars": purge_bars,
        "embargo_bars": embargo_bars,
        "extra": extra or {},
        "created_at_utc": now_utc,
    }
    conn.execute(
        """
        INSERT INTO cf_dataset_manifests (
            dataset_id, name, source_hash, feature_version, label_version,
            row_count, inspection_status, purge_bars, embargo_bars, manifest_json, created_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(dataset_id) DO NOTHING
        """,
        (
            did, name, source_hash, feature_version, label_version,
            row_count, inspection_status, purge_bars, embargo_bars, json.dumps(manifest), now_utc,
        ),
    )
    conn.commit()
    return manifest


def build_moti_data_summary(
    *,
    total_candles: int,
    free_disk_gb: float,
    prefix_invariant: bool,
    best_auc: float | None,
) -> str:
    inv_txt = "verified causal and prefix-invariant" if prefix_invariant else "showing leakage warnings"
    return (
        f"Hi Vishesh! Your historical DuckDB archive holds {total_candles:,} candles "
        f"(free disk on E: is {free_disk_gb:.2f} GB, so bulk tick downloads remain quota-guarded). "
        f"Causal features are {inv_txt}. Latest holdout AUC is {best_auc}. "
        f"Live trading remains disabled and replay stays strictly isolated from brokers."
    )
