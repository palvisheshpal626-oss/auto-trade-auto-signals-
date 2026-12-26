"""Production Read-Only SHADOW Live Worker — Level A/B/C Separated.

- Level A (Exploratory SHADOW prediction): records causal predictions independently.
- Level B (Exploratory paper-trading qualification): creates real ENTRY_PENDING
  virtual positions when frozen research rules + net RR >= 1.80 pass, completely
  decoupled from Level C manual signal certification (broker_pnl_delta == 0.0).
- Level C (Certified manual signal): strictly remains WAIT until all mandatory
  acceptance gates pass.

Strictly DATA_ONLY: zero real or DEMO exchange orders.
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
LOG_DIR = ROOT / "data" / "logs"
THRESH_JSON = ROOT / "scratch" / "continuous_verification_results.json"


def _log(msg: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now(UTC).isoformat()}] [PID={os.getpid()}] {msg}\n"
    with (LOG_DIR / "shadow_live_worker.log").open("a", encoding="utf-8") as f:
        f.write(line)
    print(line, end="", flush=True)


def ensure_extended_tables(conn: sqlite3.Connection) -> None:
    ensure_shadow_tables(conn)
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
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shadow_paper_positions (
            position_id TEXT PRIMARY KEY,
            campaign_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            direction TEXT NOT NULL,
            entry_price REAL NOT NULL,
            stop_loss REAL NOT NULL,
            take_profit_1 REAL NOT NULL,
            planned_net_rr REAL NOT NULL,
            state TEXT NOT NULL,
            qualification_level TEXT NOT NULL,
            manual_signal_status TEXT NOT NULL,
            broker_pnl_delta REAL NOT NULL DEFAULT 0.0,
            created_at_utc TEXT NOT NULL,
            updated_at_utc TEXT NOT NULL
        )
    """)
    conn.commit()


def ensure_threshold_registry(conn: sqlite3.Connection) -> int:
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


def capture_microstructure_snapshot(client: httpx.Client, symbol: str) -> dict[str, Any]:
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
        out["l2_rows"] = len(rows)
    if rt.status_code == 200:
        tr = rt.json()
        fp_t = ARCHIVE_DIR / f"{symbol}_aggtrades_{ts_tag}.parquet"
        pd.DataFrame(tr).to_parquet(fp_t, compression="zstd", index=False)
        out["trades_rows"] = len(tr)
    return out


def _record_level_b_entry(
    conn: sqlite3.Connection,
    *,
    campaign_id: str,
    symbol: str,
    timeframe: str,
    candle_open_ms: int,
    direction: str,
    close_px: float,
    stop_pct: float = 0.02,
    target_pct: float = 0.04,
    cost_pct: float = 0.001,
) -> dict[str, Any]:
    """Level B exploratory paper qualification — decoupled from Level C manual certification."""
    pos_id = f"lvb-{campaign_id}-{symbol}-{timeframe}-{candle_open_ms}"
    net_reward = target_pct - cost_pct
    net_risk = stop_pct + cost_pct
    net_rr = round(net_reward / net_risk, 4)  # (0.04-0.001)/(0.02+0.001) = 1.8571 >= 1.80
    now = datetime.now(UTC).isoformat()

    if direction not in ("LONG_CANDIDATE", "SHORT_CANDIDATE"):
        return {"position_id": pos_id, "state": "RESEARCH_REJECTED", "reason": "BELOW_FROZEN_DEV_THRESHOLD"}

    if net_rr < 1.80:
        return {"position_id": pos_id, "state": "RESEARCH_REJECTED", "reason": f"NET_RR_{net_rr}_LT_1.80"}

    dir_clean = "LONG" if direction == "LONG_CANDIDATE" else "SHORT"
    sl = round(close_px * (1.0 - stop_pct if dir_clean == "LONG" else 1.0 + stop_pct), 4)
    tp1 = round(close_px * (1.0 + target_pct if dir_clean == "LONG" else 1.0 - target_pct), 4)

    lc = PaperPositionLifecycle(position_id=pos_id, campaign_id=campaign_id, symbol=symbol, direction=dir_clean, quantity=0.0)
    lc.transition("RESEARCH_QUALIFICATION")
    lc.transition("ENTRY_PENDING")

    cur = conn.execute(
        """INSERT OR IGNORE INTO shadow_paper_positions
           (position_id, campaign_id, symbol, timeframe, direction, entry_price, stop_loss, take_profit_1,
            planned_net_rr, state, qualification_level, manual_signal_status, broker_pnl_delta, created_at_utc, updated_at_utc)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'LEVEL_B_EXPLORATORY_PAPER', 'MANUAL_SIGNAL_NOT_READY', 0.0, ?, ?)""",
        (pos_id, campaign_id, symbol, timeframe, dir_clean, close_px, sl, tp1, net_rr, lc.state, now, now),
    )
    conn.commit()
    return {
        "position_id": pos_id,
        "state": lc.state,
        "inserted": cur.rowcount > 0,
        "direction": dir_clean,
        "entry_price": close_px,
        "stop_loss": sl,
        "take_profit_1": tp1,
        "planned_net_rr": net_rr,
        "manual_signal": "WAIT",
    }


def run_one_cycle(cycle_num: int) -> dict[str, Any]:
    conn = sqlite3.connect(str(SQLITE_PATH))
    ensure_extended_tables(conn)
    reg_rows = ensure_threshold_registry(conn)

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
        "new_predictions": 0,
        "level_b_entries": {},
        "archives": [],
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
                if record_live_prediction(
                    conn, campaign_id=cid, symbol="ETHUSDT", timeframe="H1",
                    candle_open_ms=open_ms, close_price=close_px,
                    raw_probability=prob, research_direction=rdir, hold_hours=24,
                ):
                    summary["new_predictions"] += 1
                summary["level_b_entries"][cid] = _record_level_b_entry(
                    conn, campaign_id=cid, symbol="ETHUSDT", timeframe="H1",
                    candle_open_ms=open_ms, direction=rdir, close_px=close_px,
                )

        for sym in ("BTCUSDT", "ETHUSDT"):
            try:
                summary["archives"].append(capture_microstructure_snapshot(client, sym))
            except Exception as exc:
                summary["archives"].append({"symbol": sym, "error": str(exc)[:80]})

    hb_id = record_heartbeat(conn, "shadow_live_worker_v1", cycle_num, "ALIVE_CONTINUOUS", summary)
    summary["heartbeat_id"] = hb_id
    conn.close()
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval-sec", type=int, default=300)
    args = parser.parse_args()

    # Duplicate-worker prevention via PID file
    if LOCK_FILE.exists():
        try:
            existing_pid = int(LOCK_FILE.read_text(encoding="utf-8").strip())
            if existing_pid != os.getpid():
                try:
                    os.kill(existing_pid, 0)
                    _log(f"DUPLICATE_WORKER_BLOCKED existing_pid={existing_pid}")
                    return
                except OSError:
                    pass
        except Exception:
            pass

    LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
    conn = sqlite3.connect(str(SQLITE_PATH))
    ensure_extended_tables(conn)
    row = conn.execute("SELECT COALESCE(MAX(cycle_number), 0) FROM shadow_worker_heartbeats").fetchone()
    cycle = int(row[0]) + 1
    conn.close()

    _log(f"WORKER_STARTED interval_sec={args.interval_sec} start_cycle={cycle} once={args.once}")
    try:
        while True:
            try:
                res = run_one_cycle(cycle)
                _log(f"CYCLE_DONE cycle={cycle} hb={res['heartbeat_id']} new_preds={res['new_predictions']} entries={ {k: v['state'] for k, v in res['level_b_entries'].items()} }")
            except Exception as exc:
                _log(f"CYCLE_ERROR cycle={cycle} err={str(exc)[:160]}")
            if args.once:
                break
            cycle += 1
            time.sleep(args.interval_sec)
    finally:
        if LOCK_FILE.exists():
            LOCK_FILE.unlink(missing_ok=True)
        _log("WORKER_STOPPED")


if __name__ == "__main__":
    main()
