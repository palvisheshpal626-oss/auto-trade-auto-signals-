"""Production Read-Only SHADOW Live Worker (wired to PaperPositionLifecycle & Threshold Registry).

Runs either single-shot (--once) or continuous supervised loop (--interval-sec 300).
Strictly DATA_ONLY: zero exchange orders, zero broker access, manual signals stay WAIT.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import joblib
import numpy as np
import pandas as pd
from catboost import CatBoostClassifier

ROOT = Path(r"E:\AI tool for tr")
sys.path.insert(0, str(ROOT / "backend"))

from app.core.live_paper_lifecycle import PaperPositionLifecycle
from app.core.live_shadow_campaigns import (
    ensure_shadow_tables,
    record_heartbeat,
    record_live_prediction,
)

SQLITE_PATH = ROOT / "data" / "sqlite" / "trading_system.db"
MODEL_DIR = ROOT / "data" / "models" / "shadow_v1"
ARCHIVE_DIR = ROOT / "data" / "microstructure_archive"
LOCK_FILE = ROOT / "data" / "shadow_live_worker.pid"
THRESH_JSON = ROOT / "scratch" / "continuous_verification_results.json"


def ensure_threshold_registry(conn: sqlite3.Connection) -> int:
    """Persist versioned threshold registry in SQLite (Section 06)."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shadow_threshold_registry (
            campaign_id TEXT NOT NULL,
            percentile TEXT NOT NULL,
            frozen_threshold REAL NOT NULL,
            artifact_sha256 TEXT,
            target_definition TEXT NOT NULL,
            dev_split TEXT NOT NULL,
            created_at_utc TEXT NOT NULL,
            PRIMARY KEY (campaign_id, percentile)
        )
    """)
    if not THRESH_JSON.exists():
        return 0
    cv = json.loads(THRESH_JSON.read_text(encoding="utf-8"))
    thr_map = cv.get("dev_frozen_thresholds_all_4_models", {})
    key_to_cid = {
        "C01_CatBoost": ("C01", "catboost_eth_h1.cbm"),
        "C02_LightGBM": ("C02", "lgbm_eth_h1.joblib"),
        "C05_XGBoost": ("C05", "xgb_eth_h1.joblib"),
        "C06_LogReg": ("C06", "logreg_eth_h1.joblib"),
    }
    now = datetime.now(UTC).isoformat()
    inserted = 0
    for k, vals in thr_map.items():
        if k not in key_to_cid:
            continue
        cid, fname = key_to_cid[k]
        fp = MODEL_DIR / fname
        sha = hashlib.sha256(fp.read_bytes()).hexdigest() if fp.exists() else None
        for pct, thr in vals.items():
            cur = conn.execute(
                """INSERT OR REPLACE INTO shadow_threshold_registry
                   (campaign_id, percentile, frozen_threshold, artifact_sha256, target_definition, dev_split, created_at_utc)
                   VALUES (?, ?, ?, ?, 'fwd_24h_ret_gt_0', 'chronological_70pct_dev', ?)""",
                (cid, pct, float(thr), sha, now),
            )
            inserted += cur.rowcount
    conn.commit()
    return inserted


def _build_features(df_in: pd.DataFrame) -> pd.DataFrame:
    c = df_in["close"].astype(float)
    h = df_in["high"].astype(float)
    l = df_in["low"].astype(float)
    sma20 = c.rolling(20).mean()
    sma50 = c.rolling(50).mean()
    return pd.DataFrame({
        "ret5": c.pct_change(5),
        "z20": (c - sma20) / c.rolling(20).std().replace(0, np.nan),
        "sma_spread": (sma20 - sma50) / sma50.replace(0, np.nan),
        "range_pct": (h - l) / c.replace(0, np.nan),
    })


def capture_microstructure_snapshot(client: httpx.Client, symbol: str = "ETHUSDT") -> dict[str, Any]:
    """Capture live L2 snapshot + executed aggTrades into compressed Parquet archive."""
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    rb = client.get("https://fapi.binance.com/fapi/v1/depth", params={"symbol": symbol, "limit": 50})
    rt = client.get("https://fapi.binance.com/fapi/v1/aggTrades", params={"symbol": symbol, "limit": 100})
    out: dict[str, Any] = {"symbol": symbol, "ts_tag": ts_tag}
    if rb.status_code == 200:
        b = rb.json()
        rows = [{"side": "BID", "price": float(p), "qty": float(q), "last_update_id": b.get("lastUpdateId")} for p, q in b.get("bids", [])]
        rows += [{"side": "ASK", "price": float(p), "qty": float(q), "last_update_id": b.get("lastUpdateId")} for p, q in b.get("asks", [])]
        fp = ARCHIVE_DIR / f"{symbol}_l2_{ts_tag}.parquet"
        pd.DataFrame(rows).to_parquet(fp, compression="zstd", index=False)
        out["l2_parquet"] = str(fp)
        out["l2_rows"] = len(rows)
    if rt.status_code == 200:
        tr = rt.json()
        fp_t = ARCHIVE_DIR / f"{symbol}_aggtrades_{ts_tag}.parquet"
        pd.DataFrame(tr).to_parquet(fp_t, compression="zstd", index=False)
        out["trades_parquet"] = str(fp_t)
        out["trades_rows"] = len(tr)
    return out


def run_one_cycle(cycle_num: int) -> dict[str, Any]:
    conn = sqlite3.connect(str(SQLITE_PATH))
    ensure_shadow_tables(conn)
    reg_rows = ensure_threshold_registry(conn)

    # Read frozen top20_q80 thresholds directly from SQLite registry
    thr_q80 = dict(
        conn.execute(
            "SELECT campaign_id, frozen_threshold FROM shadow_threshold_registry WHERE percentile='top20_q80'"
        ).fetchall()
    )

    cb = CatBoostClassifier()
    cb.load_model(str(MODEL_DIR / "catboost_eth_h1.cbm"))
    lgbm = joblib.load(MODEL_DIR / "lgbm_eth_h1.joblib")
    xgb = joblib.load(MODEL_DIR / "xgb_eth_h1.joblib")
    lr = joblib.load(MODEL_DIR / "logreg_eth_h1.joblib")

    summary: dict[str, Any] = {
        "cycle": cycle_num,
        "pid": os.getpid(),
        "threshold_registry_rows": reg_rows,
        "lifecycle_traces": {},
        "new_predictions": 0,
    }

    with httpx.Client(timeout=10.0) as client:
        r_eth_h1 = client.get("https://fapi.binance.com/fapi/v1/klines", params={"symbol": "ETHUSDT", "interval": "1h", "limit": 80})
        if r_eth_h1.status_code == 200:
            kl = r_eth_h1.json()[:-1]
            df_live = pd.DataFrame(kl, columns=["open_ms", "open", "high", "low", "close", "vol", "ct", "qv", "n", "tb", "tq", "ig"])
            f_live = _build_features(df_live).iloc[-1:].to_numpy(dtype=float)
            open_ms = int(df_live["open_ms"].iloc[-1])
            close_px = float(df_live["close"].iloc[-1])

            for cid, mdl in [("C01", cb), ("C02", lgbm), ("C05", xgb), ("C06", lr)]:
                prob = round(float(mdl.predict_proba(f_live)[0, 1]), 5)
                thr = float(thr_q80.get(cid, 0.99))
                rdir = "LONG_CANDIDATE" if prob >= thr else "NEUTRAL"
                ins = record_live_prediction(
                    conn, campaign_id=cid, symbol="ETHUSDT", timeframe="H1",
                    candle_open_ms=open_ms, close_price=close_px,
                    raw_probability=prob, research_direction=rdir, hold_hours=24,
                )
                if ins:
                    summary["new_predictions"] += 1
                # Wire real PaperPositionLifecycle (no fabricated fills -> NOT_TRIGGERED while unvalidated!)
                pos = PaperPositionLifecycle(position_id=f"live-{cid}-{open_ms}", campaign_id=cid, symbol="ETHUSDT", direction="LONG", quantity=0.0)
                pos.transition("RESEARCH_QUALIFICATION")
                pos.transition("NOT_TRIGGERED")
                summary["lifecycle_traces"][cid] = {"raw_prob": prob, "thr_q80": thr, "research_dir": rdir, "lifecycle_state": pos.state, "broker_pnl_delta": 0.0}

        summary["microstructure_archive"] = capture_microstructure_snapshot(client, "ETHUSDT")

    hb_id = record_heartbeat(conn, "shadow_live_worker_v1", cycle_num, "ALIVE_READ_ONLY", summary)
    summary["heartbeat_id"] = hb_id
    conn.close()
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval-sec", type=int, default=300)
    args = parser.parse_args()

    LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
    cycle = 6
    try:
        while True:
            res = run_one_cycle(cycle)
            print(json.dumps(res, indent=2), flush=True)
            if args.once:
                break
            cycle += 1
            time.sleep(args.interval_sec)
    finally:
        if LOCK_FILE.exists():
            LOCK_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
