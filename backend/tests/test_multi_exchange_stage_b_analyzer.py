"""Tests for multi-exchange Stage B technical analyzer & strategy competition."""
from __future__ import annotations

from pathlib import Path
import sqlite3

from app.crypto_futures.multi_exchange_stage_b_analyzer import (
    MIN_NET_RR,
    _compute_trade_geometry,
    get_top_multi_exchange_signals,
    run_multi_exchange_stage_b_analysis,
)


def test_trade_geometry_enforces_min_net_rr_after_cost():
    sl, tp1, tp2, net_rr = _compute_trade_geometry("BUY", 100.0, 1.0, tick_size=0.01)
    assert sl is not None and tp1 is not None and tp2 is not None and net_rr is not None
    assert sl < 100.0 < tp1 < tp2
    assert net_rr >= MIN_NET_RR

    sl_s, tp1_s, tp2_s, net_rr_s = _compute_trade_geometry("SELL", 100.0, 1.0, tick_size=0.01)
    assert sl_s is not None and tp1_s is not None and tp2_s is not None and net_rr_s is not None
    assert sl_s > 100.0 > tp1_s > tp2_s
    assert net_rr_s >= MIN_NET_RR


def test_stage_b_runner_on_synthetic_trending_candles(tmp_path: Path):
    db = tmp_path / "stage_b.db"
    conn = sqlite3.connect(str(db))
    conn.execute(
        """
        CREATE TABLE cf_multi_exchange_candles (
            venue_key TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            open_time_ms INTEGER NOT NULL,
            open REAL NOT NULL,
            high REAL NOT NULL,
            low REAL NOT NULL,
            close REAL NOT NULL,
            volume REAL NOT NULL,
            updated_at_utc TEXT NOT NULL,
            PRIMARY KEY (venue_key, timeframe, open_time_ms)
        )
        """
    )
    rows = []
    # Smooth uptrend of 100 bars with increasing volume
    for i in range(100):
        px = 100.0 + i * 0.5
        rows.append((
            "BYBIT:LINEARPERPETUAL:TESTUSDT", "H1", 1700000000000 + i * 3600000,
            px - 0.2, px + 0.4, px - 0.3, px, 1000.0 + i * 20.0, "2026-12-27T00:00:00Z",
        ))
    conn.executemany("INSERT INTO cf_multi_exchange_candles VALUES (?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()

    res = run_multi_exchange_stage_b_analysis(timeframe="H1", db_path=db)
    assert res["markets_analyzed"] == 1
    assert res["qualified_manual_opportunities"] == 0
    assert res["safety_lock"]["execution_allowed"] is False

    top = get_top_multi_exchange_signals(limit=5, timeframe="H1", db_path=db)
    assert top["summary"]["markets_analyzed"] == 1


def test_is_tradifi_symbol_filters_equity_and_commodity_perps():
    from app.crypto_futures.multi_exchange_stage_b_analyzer import is_tradifi_symbol

    assert is_tradifi_symbol("DELLUSDT") is True
    assert is_tradifi_symbol("GDXUSDTM") is True
    assert is_tradifi_symbol("CIENUSDT") is True
    assert is_tradifi_symbol("ABBVUSDT") is True
    assert is_tradifi_symbol("BINANCE:TRADIFI_PERPETUAL:NVDAUSDT") is True
    assert is_tradifi_symbol("BTCUSDT") is False
    assert is_tradifi_symbol("10000CATUSDTM") is False
    assert is_tradifi_symbol("KSMUSDTM") is False
