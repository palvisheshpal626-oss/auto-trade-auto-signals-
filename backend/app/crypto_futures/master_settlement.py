"""Master Directive — Complete Economic Settlement Audit for Expired Signals.

Fetches genuine closed Binance USD-M Futures klines for every expired
directional signal (`direction IN ('LONG', 'SHORT') AND lifecycle_state = 'EXPIRED'`),
replays the exact causal post-signal bar path up to `expiry_timestamp_utc`
(plus an independent counterfactual 24h window), and persists audit records into
a dedicated SQLite table `cf_expired_signal_settlements`.

NEVER mutates or deletes original `cf_signals` records.
"""
from __future__ import annotations

import json
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

BINANCE_FAPI_KLINES = "https://fapi.binance.com/fapi/v1/klines"
DEFAULT_DB_PATH = Path(r"E:\AI tool for tr\data\sqlite\trading_system.db")

TF_MS: dict[str, int] = {
    "M1": 60_000,
    "M5": 300_000,
    "M15": 900_000,
    "M30": 1_800_000,
    "H1": 3_600_000,
    "H4": 14_400_000,
    "D1": 86_400_000,
}

TF_BINANCE_INTERVAL: dict[str, str] = {
    "M1": "1m",
    "M5": "5m",
    "M15": "15m",
    "M30": "30m",
    "H1": "1h",
    "H4": "4h",
    "D1": "1d",
}

SETTLEMENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS cf_expired_signal_settlements (
    signal_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    instrument TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    direction TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    original_lifecycle_state TEXT NOT NULL,
    original_outcome TEXT NOT NULL,
    candle_timestamp_utc TEXT NOT NULL,
    generation_timestamp_utc TEXT NOT NULL,
    expiry_timestamp_utc TEXT NOT NULL,
    entry_ref REAL,
    entry_low REAL,
    entry_high REAL,
    stop_loss REAL,
    tp1 REAL,
    tp2 REAL,
    cost_r_1x REAL,
    limit_zone_touched INTEGER NOT NULL,
    bars_in_ttl INTEGER NOT NULL,
    settlement_status TEXT NOT NULL,
    hit_tp1 INTEGER NOT NULL,
    hit_tp2 INTEGER NOT NULL,
    hit_sl INTEGER NOT NULL,
    exit_price REAL,
    exit_timestamp_utc TEXT,
    gross_r REAL,
    net_r_1x REAL,
    net_r_2x REAL,
    mae_r REAL,
    mfe_r REAL,
    bars_in_24h INTEGER NOT NULL,
    cf_24h_status TEXT,
    cf_24h_net_r_1x REAL,
    data_source TEXT NOT NULL,
    settled_at_utc TEXT NOT NULL
);
"""


def _parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(UTC)


def _fetch_binance_klines(symbol: str, interval: str, start_ms: int, end_ms: int, limit: int = 500) -> list[dict[str, Any]]:
    """Fetch closed Binance USD-M Futures klines with conservative retry on 429/transient errors."""
    params = urllib.parse.urlencode({
        "symbol": symbol.upper(),
        "interval": interval,
        "startTime": str(start_ms),
        "endTime": str(end_ms),
        "limit": str(limit),
    })
    url = f"{BINANCE_FAPI_KLINES}?{params}"
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AI-Trading-Terminal-SettlementAudit/1.0"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            bars: list[dict[str, Any]] = []
            now_ms = int(time.time() * 1000)
            for row in raw:
                open_ms = int(row[0])
                close_ms = int(row[6])
                bars.append({
                    "open_time_ms": open_ms,
                    "close_time_ms": close_ms,
                    "open": float(row[1]),
                    "high": float(row[2]),
                    "low": float(row[3]),
                    "close": float(row[4]),
                    "volume": float(row[5]),
                    "is_closed": close_ms <= now_ms,
                })
            return bars
        except urllib.error.HTTPError as e:
            if e.code in (429, 418):
                time.sleep(2.0 * (attempt + 1))
                continue
            if e.code in (400, 404):
                return []
            time.sleep(0.5 * (attempt + 1))
        except Exception:
            time.sleep(0.5 * (attempt + 1))
    return []


def _replay_signal_bars(
    sig: dict[str, Any],
    bars: list[dict[str, Any]],
    window_end_ms: int,
) -> dict[str, Any]:
    """Replay causal closed bars strictly after `candle_timestamp_utc` up to `window_end_ms`."""
    sig_dt = _parse_iso(sig["candle_timestamp_utc"])
    sig_ms = int(sig_dt.timestamp() * 1000)
    post = [
        b for b in bars
        if b["is_closed"] and b["open_time_ms"] > sig_ms and b["open_time_ms"] <= window_end_ms
    ]
    post.sort(key=lambda x: x["open_time_ms"])

    entry_ref = float(sig.get("entry_ref") or 0.0)
    entry_low = float(sig.get("entry_low") or entry_ref)
    entry_high = float(sig.get("entry_high") or entry_ref)
    sl = float(sig.get("stop_loss") or 0.0)
    tp1 = float(sig["tp1"]) if sig.get("tp1") is not None else None
    tp2 = float(sig["tp2"]) if sig.get("tp2") is not None else None
    rr1 = float(sig["risk_reward_tp1"]) if sig.get("risk_reward_tp1") is not None else 1.5
    rr2 = float(sig["risk_reward_tp2"]) if sig.get("risk_reward_tp2") is not None else 2.5
    cost_r = float(sig.get("estimated_total_cost_r") or 0.0)
    direction = str(sig.get("direction") or "").upper()
    risk = abs(entry_ref - sl) if (entry_ref > 0 and sl > 0) else 0.0

    if not post or risk <= 0 or direction not in ("LONG", "SHORT"):
        return {
            "bars": len(post),
            "zone_touched": 0,
            "status": "DATA_UNAVAILABLE",
            "hit_tp1": 0,
            "hit_tp2": 0,
            "hit_sl": 0,
            "exit_price": None,
            "exit_ts": None,
            "gross_r": None,
            "net_r_1x": None,
            "net_r_2x": None,
            "mae_r": None,
            "mfe_r": None,
        }

    zone_touched = 0
    hit_tp1 = False
    hit_tp2 = False
    hit_sl = False
    exit_price = post[-1]["close"]
    exit_ts_ms = post[-1]["close_time_ms"]
    mae_r = 0.0
    mfe_r = 0.0
    status = ""
    gross_r = 0.0

    for b in post:
        if b["low"] <= entry_high and b["high"] >= entry_low:
            zone_touched = 1

        if direction == "LONG":
            fav_r = (b["high"] - entry_ref) / risk
            adv_r = (entry_ref - b["low"]) / risk
            bar_sl = b["low"] <= sl
            bar_tp1 = tp1 is not None and b["high"] >= tp1
            bar_tp2 = tp2 is not None and b["high"] >= tp2
        else:
            fav_r = (entry_ref - b["low"]) / risk
            adv_r = (b["high"] - entry_ref) / risk
            bar_sl = b["high"] >= sl
            bar_tp1 = tp1 is not None and b["low"] <= tp1
            bar_tp2 = tp2 is not None and b["low"] <= tp2

        if fav_r > mfe_r:
            mfe_r = fav_r
        if adv_r > mae_r:
            mae_r = adv_r

        # Conservative rule: SL wins on ambiguous same-bar touch
        if bar_sl:
            hit_sl = True
            exit_price = sl
            exit_ts_ms = b["close_time_ms"]
            if not hit_tp1:
                gross_r = -1.0
                status = "MISSED_SL_LOSS"
            else:
                gross_r = round(0.5 * rr1 - 0.5, 4)
                status = "MISSED_TP1_THEN_SL"
            break

        if bar_tp2:
            if not hit_tp1:
                hit_tp1 = True
            hit_tp2 = True
            exit_price = tp2
            exit_ts_ms = b["close_time_ms"]
            gross_r = round(0.5 * rr1 + 0.5 * rr2, 4)
            status = "MISSED_TP2_WIN"
            break

        if bar_tp1 and not hit_tp1:
            hit_tp1 = True

    if not status:
        last_close = post[-1]["close"]
        exit_price = last_close
        exit_ts_ms = post[-1]["close_time_ms"]
        mtm_r = ((last_close - entry_ref) / risk) if direction == "LONG" else ((entry_ref - last_close) / risk)
        if hit_tp1:
            gross_r = round(0.5 * rr1 + 0.5 * mtm_r, 4)
            status = "MISSED_TP1_THEN_TIME_EXIT"
        else:
            gross_r = round(mtm_r, 4)
            net_tmp = gross_r - cost_r
            if abs(net_tmp) <= 0.05:
                status = "TIME_EXIT_FLAT"
            elif net_tmp > 0.05:
                status = "TIME_EXIT_PROFIT"
            else:
                status = "TIME_EXIT_LOSS"

    net_1x = round(gross_r - cost_r, 4)
    net_2x = round(gross_r - 2.0 * cost_r, 4)
    exit_ts_iso = datetime.fromtimestamp(exit_ts_ms / 1000.0, tz=UTC).isoformat()
    return {
        "bars": len(post),
        "zone_touched": zone_touched,
        "status": status,
        "hit_tp1": 1 if hit_tp1 else 0,
        "hit_tp2": 1 if hit_tp2 else 0,
        "hit_sl": 1 if hit_sl else 0,
        "exit_price": round(float(exit_price), 8),
        "exit_ts": exit_ts_iso,
        "gross_r": round(gross_r, 4),
        "net_r_1x": net_1x,
        "net_r_2x": net_2x,
        "mae_r": round(mae_r, 4),
        "mfe_r": round(mfe_r, 4),
    }


def _calc_metrics(rs: list[float]) -> dict[str, Any]:
    if not rs:
        return {"n": 0, "wins": 0, "losses": 0, "win_rate_pct": 0.0, "expectancy_r": 0.0, "profit_factor": 0.0, "total_r": 0.0, "max_dd_r": 0.0}
    wins = sum(1 for r in rs if r > 0)
    losses = sum(1 for r in rs if r < 0)
    gross_win = sum(r for r in rs if r > 0)
    gross_loss = abs(sum(r for r in rs if r < 0))
    eq = peak = max_dd = 0.0
    for r in rs:
        eq += r
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd
    return {
        "n": len(rs),
        "wins": wins,
        "losses": losses,
        "win_rate_pct": round(wins / len(rs) * 100.0, 2),
        "expectancy_r": round(sum(rs) / len(rs), 4),
        "profit_factor": round(gross_win / gross_loss, 3) if gross_loss > 0 else (99.0 if gross_win > 0 else 0.0),
        "total_r": round(sum(rs), 4),
        "max_dd_r": round(max_dd, 4),
    }


def run_expired_signal_settlement_audit(db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Settle every expired directional signal economically using real Binance Futures klines."""
    run_id = f"settle-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    now_iso = datetime.now(UTC).isoformat()
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(SETTLEMENT_SCHEMA)

    rows = conn.execute("""
        SELECT payload_json FROM cf_signals
        WHERE direction IN ('LONG', 'SHORT') AND lifecycle_state = 'EXPIRED'
        ORDER BY generation_timestamp_utc ASC
    """).fetchall()
    resolved_rows = conn.execute("""
        SELECT payload_json FROM cf_signals
        WHERE direction IN ('LONG', 'SHORT') AND lifecycle_state IN ('TP2_HIT', 'SL_HIT')
        ORDER BY generation_timestamp_utc ASC
    """).fetchall()

    expired_sigs = [json.loads(r["payload_json"]) for r in rows]
    resolved_sigs = [json.loads(r["payload_json"]) for r in resolved_rows]

    # Group by (instrument, timeframe) to fetch each symbol's window ONCE
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for s in expired_sigs:
        groups[(s["instrument"].upper(), s["timeframe"].upper())].append(s)

    kline_cache: dict[tuple[str, str], list[dict[str, Any]]] = {}
    fetch_failures = 0
    for (sym, tf), group_sigs in groups.items():
        interval = TF_BINANCE_INTERVAL.get(tf, "15m")
        min_ms = min(int(_parse_iso(s["candle_timestamp_utc"]).timestamp() * 1000) for s in group_sigs)
        max_exp_ms = max(int(_parse_iso(s["expiry_timestamp_utc"]).timestamp() * 1000) for s in group_sigs)
        end_ms = max_exp_ms + 24 * 3_600_000
        bars = _fetch_binance_klines(sym, interval, min_ms, end_ms, limit=500)
        if not bars:
            fetch_failures += 1
        kline_cache[(sym, tf)] = bars
        time.sleep(0.03)  # gentle pacing

    settled_records: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()
    cf_24h_counts: Counter[str] = Counter()
    by_strategy: dict[str, list[float]] = defaultdict(list)
    by_direction: dict[str, list[float]] = defaultdict(list)
    ttl_rs_1x: list[float] = []
    ttl_rs_2x: list[float] = []
    cf24_rs_1x: list[float] = []
    zone_touched_total = 0

    for s in expired_sigs:
        sym = s["instrument"].upper()
        tf = s["timeframe"].upper()
        bars = kline_cache.get((sym, tf), [])
        exp_ms = int(_parse_iso(s["expiry_timestamp_utc"]).timestamp() * 1000)
        sig_ms = int(_parse_iso(s["candle_timestamp_utc"]).timestamp() * 1000)
        ttl_res = _replay_signal_bars(s, bars, exp_ms)
        cf24_res = _replay_signal_bars(s, bars, sig_ms + 24 * 3_600_000)

        zone_touched_total += ttl_res["zone_touched"]
        status_counts[ttl_res["status"]] += 1
        cf_24h_counts[cf24_res["status"]] += 1

        if ttl_res["net_r_1x"] is not None:
            ttl_rs_1x.append(ttl_res["net_r_1x"])
            ttl_rs_2x.append(ttl_res["net_r_2x"])
            by_strategy[s["strategy_id"]].append(ttl_res["net_r_1x"])
            by_direction[s["direction"]].append(ttl_res["net_r_1x"])
        if cf24_res["net_r_1x"] is not None:
            cf24_rs_1x.append(cf24_res["net_r_1x"])

        rec = {
            "signal_id": s["signal_id"],
            "run_id": run_id,
            "instrument": sym,
            "timeframe": tf,
            "direction": s["direction"],
            "strategy_id": s["strategy_id"],
            "original_lifecycle_state": s["lifecycle_state"],
            "original_outcome": s.get("outcome") or "EXPIRED",
            "candle_timestamp_utc": s["candle_timestamp_utc"],
            "generation_timestamp_utc": s["generation_timestamp_utc"],
            "expiry_timestamp_utc": s["expiry_timestamp_utc"],
            "entry_ref": s.get("entry_ref"),
            "entry_low": s.get("entry_low"),
            "entry_high": s.get("entry_high"),
            "stop_loss": s.get("stop_loss"),
            "tp1": s.get("tp1"),
            "tp2": s.get("tp2"),
            "cost_r_1x": s.get("estimated_total_cost_r"),
            "limit_zone_touched": ttl_res["zone_touched"],
            "bars_in_ttl": ttl_res["bars"],
            "settlement_status": ttl_res["status"],
            "hit_tp1": ttl_res["hit_tp1"],
            "hit_tp2": ttl_res["hit_tp2"],
            "hit_sl": ttl_res["hit_sl"],
            "exit_price": ttl_res["exit_price"],
            "exit_timestamp_utc": ttl_res["exit_ts"],
            "gross_r": ttl_res["gross_r"],
            "net_r_1x": ttl_res["net_r_1x"],
            "net_r_2x": ttl_res["net_r_2x"],
            "mae_r": ttl_res["mae_r"],
            "mfe_r": ttl_res["mfe_r"],
            "bars_in_24h": cf24_res["bars"],
            "cf_24h_status": cf24_res["status"],
            "cf_24h_net_r_1x": cf24_res["net_r_1x"],
            "data_source": "BINANCE_FAPI_KLINES",
            "settled_at_utc": now_iso,
        }
        settled_records.append(rec)
        conn.execute("""
            INSERT OR REPLACE INTO cf_expired_signal_settlements VALUES (
                :signal_id, :run_id, :instrument, :timeframe, :direction, :strategy_id,
                :original_lifecycle_state, :original_outcome,
                :candle_timestamp_utc, :generation_timestamp_utc, :expiry_timestamp_utc,
                :entry_ref, :entry_low, :entry_high, :stop_loss, :tp1, :tp2, :cost_r_1x,
                :limit_zone_touched, :bars_in_ttl, :settlement_status,
                :hit_tp1, :hit_tp2, :hit_sl, :exit_price, :exit_timestamp_utc,
                :gross_r, :net_r_1x, :net_r_2x, :mae_r, :mfe_r,
                :bars_in_24h, :cf_24h_status, :cf_24h_net_r_1x,
                :data_source, :settled_at_utc
            )
        """, rec)

    conn.commit()
    conn.close()

    # Reconciled combined economic picture (resolved TP2/SL + settled expired)
    orig_rs = [float(s["realized_net_r"]) for s in resolved_sigs if s.get("realized_net_r") is not None]
    combined_rs = orig_rs + ttl_rs_1x

    summary = {
        "run_id": run_id,
        "settled_at_utc": now_iso,
        "total_expired_directional": len(expired_sigs),
        "distinct_symbol_tf_fetched": len(groups),
        "fetch_failures": fetch_failures,
        "limit_zone_touched_count": zone_touched_total,
        "limit_zone_not_touched_count": len(expired_sigs) - zone_touched_total,
        "settlement_status_breakdown": dict(status_counts.most_common()),
        "counterfactual_24h_breakdown": dict(cf_24h_counts.most_common()),
        "expired_only_ttl_1x_metrics": _calc_metrics(ttl_rs_1x),
        "expired_only_ttl_2x_metrics": _calc_metrics(ttl_rs_2x),
        "expired_only_cf_24h_1x_metrics": _calc_metrics(cf24_rs_1x),
        "original_tp2_sl_resolved_metrics": _calc_metrics(orig_rs),
        "combined_full_economic_metrics": _calc_metrics(combined_rs),
        "by_strategy_ttl_1x": {k: _calc_metrics(v) for k, v in sorted(by_strategy.items())},
        "by_direction_ttl_1x": {k: _calc_metrics(v) for k, v in sorted(by_direction.items())},
        "original_cf_signals_mutated": False,
        "table": "cf_expired_signal_settlements",
    }
    out_path = Path(r"E:\AI tool for tr\scratch\master_expired_settlement_results.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    res = run_expired_signal_settlement_audit()
    print(json.dumps(res, indent=2))
