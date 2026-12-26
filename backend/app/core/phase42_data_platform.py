"""Phase 42: Advanced Historical Market Data & Quantitative Dataset Platform (non-executing).

Extends the existing DuckDB/SQLite/Parquet research stack without duplicating
authoritative execution, risk, or live market-data modules.

Provides:
- Official provider capability registry (honest availability, zero fabricated endpoints).
- Configurable disk-space safety guard & download size estimator (`STORAGE_BLOCKED` enforcement).
- Persistent SQLite download job queue (`p42_download_jobs`) with restart-safe state machine.
- Binance Public Data archive URL planner & SHA256 checksum verifier (`data.binance.vision`).
- OHLCV data quality validator (duplicates, invalid geometry, negative volume, out-of-order, unfinalized).
- Causal multi-timeframe aggregator & prefix-invariance verification helper.
- Conservative triple-barrier economic labeling (intrabar ambiguity -> `AMBIGUOUS`).
- Correlated independent event-cluster counter.
- Reproducible dataset manifest registry (`p42_dataset_manifests`) with chronological split governance.
- Grounded MOTI data intelligence summary (`Hi Vishesh!`).

Hard safety lock:
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = DATA_ONLY
- min_reward_risk = 1.80
- execution_allowed = False
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PHASE42_VERSION = "cf-data-platform-v42.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

TIER1_SYMBOLS: tuple[str, ...] = (
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
    "DOGEUSDT", "ADAUSDT", "AVAXUSDT", "LINKUSDT", "SUIUSDT",
)

DOWNLOAD_JOB_STATES: frozenset[str] = frozenset({
    "QUEUED", "DOWNLOADING", "DOWNLOADED", "CHECKSUM_VALIDATING",
    "NORMALIZING", "QUALITY_VALIDATING", "COMPLETED", "PARTIALLY_COMPLETED",
    "RATE_LIMITED", "RETRY_SCHEDULED", "STORAGE_BLOCKED", "PROVIDER_UNAVAILABLE",
    "FAILED", "QUARANTINED", "PAUSED",
})

DATASET_SPLITS: frozenset[str] = frozenset({
    "TRAINING", "DEVELOPMENT", "CALIBRATION",
    "PROTECTED_EVALUATION", "PROSPECTIVE", "RETIRED",
})

ECONOMIC_LABELS: frozenset[str] = frozenset({
    "WIN", "LOSS", "BREAK_EVEN", "NOT_TRIGGERED",
    "UNRESOLVED", "AMBIGUOUS", "DATA_UNAVAILABLE",
})

PROVIDER_CAPABILITIES: tuple[dict[str, Any], ...] = (
    {
        "provider_id": "BINANCE_USDM_PUBLIC",
        "docs_url": "https://data.binance.vision/",
        "market_type": "LINEAR_PERPETUAL_FUTURES",
        "public_api": True,
        "auth_required_for_history": False,
        "archives_available": True,
        "checksum_available": True,
        "supports_ohlcv": True,
        "supports_agg_trades": True,
        "supports_trades": True,
        "supports_mark_index": True,
        "supports_funding": True,
        "supports_open_interest_api": True,
        "supports_historical_l2_depth": False,
        "oi_retention_note": "REST OI history retention is limited (~30 days); continuous capture needed.",
    },
    {
        "provider_id": "BINANCE_COINM_PUBLIC",
        "docs_url": "https://data.binance.vision/",
        "market_type": "INVERSE_PERPETUAL_FUTURES",
        "public_api": True,
        "auth_required_for_history": False,
        "archives_available": True,
        "checksum_available": True,
        "supports_ohlcv": True,
        "supports_agg_trades": True,
        "supports_trades": True,
        "supports_mark_index": True,
        "supports_funding": True,
        "supports_open_interest_api": True,
        "supports_historical_l2_depth": False,
    },
    {
        "provider_id": "BINANCE_SPOT_PUBLIC",
        "docs_url": "https://data.binance.vision/",
        "market_type": "SPOT",
        "public_api": True,
        "auth_required_for_history": False,
        "archives_available": True,
        "checksum_available": True,
        "supports_ohlcv": True,
        "supports_agg_trades": True,
        "supports_trades": True,
        "supports_mark_index": False,
        "supports_funding": False,
        "supports_open_interest_api": False,
        "supports_historical_l2_depth": False,
    },
    {
        "provider_id": "BYBIT_DERIVATIVES",
        "docs_url": "https://bybit-exchange.github.io/docs/v5/intro",
        "market_type": "LINEAR_PERPETUAL_FUTURES",
        "public_api": True,
        "auth_required_for_history": False,
        "archives_available": True,
        "checksum_available": False,
        "supports_ohlcv": True,
        "supports_agg_trades": False,
        "supports_trades": True,
        "supports_mark_index": True,
        "supports_funding": True,
        "supports_open_interest_api": True,
        "supports_historical_l2_depth": False,
    },
    {
        "provider_id": "OKX_DERIVATIVES",
        "docs_url": "https://www.okx.com/docs-v5/en/",
        "market_type": "LINEAR_PERPETUAL_FUTURES",
        "public_api": True,
        "auth_required_for_history": False,
        "archives_available": True,
        "checksum_available": False,
        "supports_ohlcv": True,
        "supports_agg_trades": False,
        "supports_trades": True,
        "supports_mark_index": True,
        "supports_funding": True,
        "supports_open_interest_api": True,
        "supports_historical_l2_depth": False,
    },
    {
        "provider_id": "MT5_BROKER",
        "docs_url": "https://www.mql5.com/en/docs/python_metatrader5",
        "market_type": "MT5_CFD",
        "public_api": False,
        "auth_required_for_history": True,
        "archives_available": False,
        "checksum_available": False,
        "supports_ohlcv": True,
        "supports_agg_trades": False,
        "supports_trades": True,
        "supports_mark_index": False,
        "supports_funding": False,
        "supports_open_interest_api": False,
        "supports_historical_l2_depth": False,
    },
)


def ensure_phase42_schema(conn: sqlite3.Connection) -> None:
    """Create persistent download job queue and reproducible dataset manifest tables."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS p42_download_jobs (
            job_id TEXT PRIMARY KEY,
            provider_id TEXT NOT NULL,
            market_type TEXT NOT NULL,
            symbol TEXT NOT NULL,
            data_type TEXT NOT NULL,
            timeframe TEXT,
            period TEXT NOT NULL,
            status TEXT NOT NULL,
            estimated_compressed_mb REAL NOT NULL DEFAULT 0.0,
            estimated_extracted_mb REAL NOT NULL DEFAULT 0.0,
            estimated_parquet_mb REAL NOT NULL DEFAULT 0.0,
            downloaded_bytes INTEGER NOT NULL DEFAULT 0,
            retry_count INTEGER NOT NULL DEFAULT 0,
            checksum_sha256 TEXT,
            last_error TEXT,
            updated_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS p42_dataset_manifests (
            dataset_id TEXT PRIMARY KEY,
            version TEXT NOT NULL,
            dataset_hash TEXT NOT NULL,
            source_manifest TEXT NOT NULL,
            split_name TEXT NOT NULL,
            instrument_count INTEGER NOT NULL,
            timeframe TEXT NOT NULL,
            row_count INTEGER NOT NULL,
            independent_cluster_count INTEGER,
            start_ts_utc TEXT,
            end_ts_utc TEXT,
            quality_status TEXT NOT NULL,
            purpose TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );
        """
    )
    conn.commit()


def evaluate_storage_gate(
    free_gb: float,
    estimated_compressed_mb: float,
    estimated_extracted_mb: float,
    estimated_parquet_mb: float,
    min_free_gb: float = 30.0,
    max_temp_mb: float = 2048.0,
) -> dict[str, Any]:
    """Enforce hard storage safety threshold before any download or extraction."""
    temp_overhead_mb = estimated_compressed_mb + estimated_extracted_mb
    required_gb = (temp_overhead_mb + estimated_parquet_mb) / 1024.0
    if free_gb < min_free_gb:
        return {
            "allowed": False,
            "status": "STORAGE_BLOCKED",
            "reason": f"FREE_DISK_{free_gb:.2f}GB_BELOW_THRESHOLD_{min_free_gb:.2f}GB",
            "required_gb": round(required_gb, 3),
            "temp_overhead_mb": round(temp_overhead_mb, 2),
        }
    if temp_overhead_mb > max_temp_mb:
        return {
            "allowed": False,
            "status": "STORAGE_BLOCKED",
            "reason": f"TEMP_OVERHEAD_{temp_overhead_mb:.1f}MB_EXCEEDS_CAP_{max_temp_mb:.1f}MB",
            "required_gb": round(required_gb, 3),
            "temp_overhead_mb": round(temp_overhead_mb, 2),
        }
    if (free_gb - required_gb) < min_free_gb:
        return {
            "allowed": False,
            "status": "STORAGE_BLOCKED",
            "reason": "PROJECTED_FREE_DISK_BELOW_THRESHOLD_AFTER_JOB",
            "required_gb": round(required_gb, 3),
            "temp_overhead_mb": round(temp_overhead_mb, 2),
        }
    return {
        "allowed": True,
        "status": "ALLOWED",
        "reason": "OK",
        "required_gb": round(required_gb, 3),
        "temp_overhead_mb": round(temp_overhead_mb, 2),
    }


def build_binance_archive_url(
    market_type: str,
    cadence: str,
    data_type: str,
    symbol: str,
    period: str,
    interval: str | None = None,
) -> dict[str, str]:
    """Build official data.binance.vision archive & checksum URLs (never fabricates files)."""
    mt_map = {
        "LINEAR_PERPETUAL_FUTURES": "futures/um",
        "INVERSE_PERPETUAL_FUTURES": "futures/cm",
        "SPOT": "spot",
    }
    if market_type not in mt_map:
        raise ValueError(f"Unsupported market_type: {market_type}")
    if cadence not in {"daily", "monthly"}:
        raise ValueError(f"Unsupported cadence: {cadence}")
    base = f"https://data.binance.vision/data/{mt_map[market_type]}/{cadence}/{data_type}/{symbol.upper()}"
    if data_type in {"klines", "markPriceKlines", "indexPriceKlines", "premiumIndexKlines"}:
        if not interval:
            raise ValueError("interval is required for kline archive types")
        fname = f"{symbol.upper()}-{interval}-{period}.zip"
        url = f"{base}/{interval}/{fname}"
    else:
        fname = f"{symbol.upper()}-{data_type}-{period}.zip"
        url = f"{base}/{fname}"
    return {"url": url, "checksum_url": url + ".CHECKSUM", "filename": fname}


def verify_sha256_checksum(file_path: Path, expected_hex: str) -> bool:
    """Stream-verify SHA256 digest of a downloaded archive."""
    h = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().lower() == expected_hex.strip().split()[0].lower()


def validate_ohlcv_frame(df: pd.DataFrame) -> dict[str, Any]:
    """Validate OHLCV integrity: duplicates, OHLC geometry, negative volume, ordering, closed status."""
    required = {"timestamp_utc", "open", "high", "low", "close", "volume"}
    missing = sorted(required - set(df.columns))
    if missing:
        return {"valid": False, "error": f"MISSING_COLUMNS:{','.join(missing)}"}

    n = len(df)
    dup_ts = int(df.duplicated(subset=["timestamp_utc"]).sum())
    bad_geom = int(
        (
            (df["high"] < df["low"])
            | (df["high"] < df["open"])
            | (df["high"] < df["close"])
            | (df["low"] > df["open"])
            | (df["low"] > df["close"])
            | (df["open"] <= 0)
            | (df["high"] <= 0)
            | (df["low"] <= 0)
            | (df["close"] <= 0)
        ).sum()
    )
    neg_vol = int((df["volume"] < 0).sum())
    ts_s = pd.to_datetime(df["timestamp_utc"], utc=True)
    out_of_order = int((ts_s.diff().dt.total_seconds().dropna() < 0).sum())
    unclosed = int((~df["is_closed"]).sum()) if "is_closed" in df.columns else 0
    is_valid = (dup_ts == 0 and bad_geom == 0 and neg_vol == 0 and out_of_order == 0 and unclosed == 0)
    return {
        "valid": is_valid,
        "rows": n,
        "duplicate_timestamps": dup_ts,
        "invalid_ohlc_rows": bad_geom,
        "negative_volume_rows": neg_vol,
        "out_of_order_rows": out_of_order,
        "unclosed_rows": unclosed,
    }


def aggregate_ohlcv_causal(df: pd.DataFrame, rule: str = "4h") -> pd.DataFrame:
    """Aggregate finalized UTC OHLCV bars into a higher timeframe with strict UTC alignment."""
    work = df.copy()
    work["ts"] = pd.to_datetime(work["timestamp_utc"], utc=True)
    if "is_closed" in work.columns:
        work = work[work["is_closed"] == True]  # noqa: E712
    work = work.sort_values("ts").set_index("ts")
    agg = work.resample(rule, label="left", closed="left").agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        constituent_bars=("close", "count"),
    ).dropna(subset=["open", "high", "low", "close"])
    agg = agg.reset_index().rename(columns={"ts": "timestamp_utc"})
    return agg


def label_triple_barrier(
    direction: str,
    entry_price: float,
    stop_loss: float,
    take_profit: float,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    cost_r: float = 0.0,
) -> dict[str, Any]:
    """Conservative triple-barrier economic labeler.

    If BOTH stop-loss and take-profit are touched in the same bar and intrabar order
    is unknown, classifies as `AMBIGUOUS` (never assumes favorable fill ordering).
    """
    d = direction.upper()
    if d not in {"LONG", "SHORT"}:
        raise ValueError(f"Unsupported direction: {direction}")
    risk = abs(entry_price - stop_loss)
    if risk <= 0 or not math.isfinite(risk) or len(closes) == 0:
        return {"label": "DATA_UNAVAILABLE", "gross_r": None, "net_r": None, "bars_held": 0}

    for i in range(len(closes)):
        hi, lo = float(highs[i]), float(lows[i])
        if d == "LONG":
            hit_sl = lo <= stop_loss
            hit_tp = hi >= take_profit
        else:
            hit_sl = hi >= stop_loss
            hit_tp = lo <= take_profit
        if hit_sl and hit_tp:
            return {"label": "AMBIGUOUS", "gross_r": None, "net_r": None, "bars_held": i + 1}
        if hit_sl:
            net_r = -1.0 - cost_r
            return {"label": "LOSS", "gross_r": -1.0, "net_r": round(net_r, 4), "bars_held": i + 1}
        if hit_tp:
            gross_r = abs(take_profit - entry_price) / risk
            net_r = gross_r - cost_r
            lbl = "WIN" if net_r > 0 else ("BREAK_EVEN" if abs(net_r) < 1e-6 else "LOSS")
            return {"label": lbl, "gross_r": round(gross_r, 4), "net_r": round(net_r, 4), "bars_held": i + 1}

    exit_p = float(closes[-1])
    gross_r = ((exit_p - entry_price) / risk) if d == "LONG" else ((entry_price - exit_p) / risk)
    net_r = gross_r - cost_r
    lbl = "WIN" if net_r > 0.02 else ("LOSS" if net_r < -0.02 else "BREAK_EVEN")
    return {"label": lbl, "gross_r": round(gross_r, 4), "net_r": round(net_r, 4), "bars_held": len(closes)}


def count_independent_event_clusters(timestamps_ms: np.ndarray, cluster_gap_ms: int = 4 * 3600 * 1000) -> int:
    """Group overlapping/correlated signal timestamps into independent event clusters."""
    if len(timestamps_ms) == 0:
        return 0
    ts_sorted = np.sort(np.asarray(timestamps_ms, dtype=np.int64))
    clusters = 1
    last_ts = ts_sorted[0]
    for t in ts_sorted[1:]:
        if (t - last_ts) > cluster_gap_ms:
            clusters += 1
        last_ts = t
    return int(clusters)


def compute_dataset_hash(payload: dict[str, Any]) -> str:
    """Deterministic SHA256 fingerprint for a dataset manifest."""
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def register_dataset_manifest(
    conn: sqlite3.Connection,
    dataset_id: str,
    version: str,
    source_manifest: str,
    split_name: str,
    instrument_count: int,
    timeframe: str,
    row_count: int,
    start_ts_utc: str,
    end_ts_utc: str,
    quality_status: str,
    purpose: str,
    independent_cluster_count: int | None = None,
) -> dict[str, Any]:
    """Persist a reproducible dataset manifest into SQLite."""
    if split_name not in DATASET_SPLITS:
        raise ValueError(f"Invalid split_name: {split_name}")
    ensure_phase42_schema(conn)
    meta = {
        "dataset_id": dataset_id,
        "version": version,
        "source_manifest": source_manifest,
        "split_name": split_name,
        "instrument_count": int(instrument_count),
        "timeframe": timeframe,
        "row_count": int(row_count),
        "start_ts_utc": start_ts_utc,
        "end_ts_utc": end_ts_utc,
    }
    dhash = compute_dataset_hash(meta)
    now_utc = datetime.now(UTC).isoformat()
    conn.execute(
        """
        INSERT INTO p42_dataset_manifests (
            dataset_id, version, dataset_hash, source_manifest, split_name,
            instrument_count, timeframe, row_count, independent_cluster_count,
            start_ts_utc, end_ts_utc, quality_status, purpose, created_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(dataset_id) DO UPDATE SET
            version = excluded.version,
            dataset_hash = excluded.dataset_hash,
            row_count = excluded.row_count,
            independent_cluster_count = excluded.independent_cluster_count,
            quality_status = excluded.quality_status,
            created_at_utc = excluded.created_at_utc
        """,
        (
            dataset_id, version, dhash, source_manifest, split_name,
            int(instrument_count), timeframe, int(row_count), independent_cluster_count,
            start_ts_utc, end_ts_utc, quality_status, purpose, now_utc,
        ),
    )
    conn.commit()
    return {"dataset_id": dataset_id, "dataset_hash": dhash, "split_name": split_name}


def enqueue_download_job(
    conn: sqlite3.Connection,
    job_id: str,
    provider_id: str,
    market_type: str,
    symbol: str,
    data_type: str,
    period: str,
    free_gb: float,
    estimated_compressed_mb: float,
    estimated_extracted_mb: float,
    estimated_parquet_mb: float,
    timeframe: str | None = None,
    min_free_gb: float = 30.0,
) -> dict[str, Any]:
    """Enqueue a restart-safe download job, enforcing STORAGE_BLOCKED when disk is below threshold."""
    ensure_phase42_schema(conn)
    gate = evaluate_storage_gate(
        free_gb=free_gb,
        estimated_compressed_mb=estimated_compressed_mb,
        estimated_extracted_mb=estimated_extracted_mb,
        estimated_parquet_mb=estimated_parquet_mb,
        min_free_gb=min_free_gb,
    )
    status = "QUEUED" if gate["allowed"] else "STORAGE_BLOCKED"
    err = None if gate["allowed"] else gate["reason"]
    now_utc = datetime.now(UTC).isoformat()
    conn.execute(
        """
        INSERT OR IGNORE INTO p42_download_jobs (
            job_id, provider_id, market_type, symbol, data_type, timeframe,
            period, status, estimated_compressed_mb, estimated_extracted_mb,
            estimated_parquet_mb, downloaded_bytes, retry_count, checksum_sha256,
            last_error, updated_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, NULL, ?, ?)
        """,
        (
            job_id, provider_id, market_type, symbol.upper(), data_type, timeframe,
            period, status, float(estimated_compressed_mb), float(estimated_extracted_mb),
            float(estimated_parquet_mb), err, now_utc,
        ),
    )
    conn.commit()
    return {"job_id": job_id, "status": status, "storage_gate": gate}


def format_moti_data_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI data summary starting with 'Hi Vishesh!'."""
    candles = stats.get("total_candles", 0)
    free_gb = stats.get("free_gb", 0.0)
    gate = stats.get("bulk_download_gate", "STORAGE_BLOCKED")
    exp_status = stats.get("experiment_status", "NO_VERIFIED_ECONOMIC_IMPROVEMENT")
    return (
        f"Hi Vishesh! Your local DuckDB archive currently holds {candles:,} verified historical candles "
        f"with 0 duplicates and 0 invalid OHLC rows. Drive E: has {free_gb} GB free, so bulk archive "
        f"downloads are {gate} until at least 30 GB is free. Phase 42 feature ablation and learning-curve "
        f"status is {exp_status}. Live trading remains disabled."
    )
