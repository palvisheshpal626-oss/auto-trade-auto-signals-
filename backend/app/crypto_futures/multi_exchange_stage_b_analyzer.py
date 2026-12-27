"""Multi-Exchange Stage B Technical Analysis & Strategy Competition Engine.

Runs REAL causal technical analysis + 4-strategy competition (Trend Continuation,
Breakout, Pullback, Momentum/Mean-Reversion) over ALL venue contracts stored in
`cf_multi_exchange_candles` (zero Binance substitution, zero fabricated data).

Strictly preserves safety locks:
- Directional signals are clearly marked RESEARCH_ONLY until OOS + BSS + M18 pass.
- Planned Stop-Loss / Take-Profit geometry enforces net R:R >= 1.80 (after 20 bps RT cost).
- Never forces BUY or SELL when conditions conflict or history is insufficient.
"""
from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
import sqlite3
import time
from typing import Any

import numpy as np

from app.core.universal_intelligence_engine import DB_PATH, SAFETY_LOCK

ANALYZER_VERSION = "multi-exch-stage-b-v2.0.0"
DEFAULT_COST_BPS_RT = 20.0  # conservative 20 bps round-trip fees + slippage
MIN_NET_RR = 1.80
MIN_CANDLES_REQUIRED = 50

# Non-crypto underlying equity/ETF/commodity/index perpetuals excluded from pure Crypto F&O rankings
_TRADIFI_BASE_SET = {
    "AAPL", "ABBV", "ACN", "AKAM", "AMD", "AMGN", "AMZN", "ANT", "ARTY", "ASE",
    "BRENT", "BX", "BZ", "CCJ", "CIEN", "CL", "COIN", "CRCL", "DELL", "ETN",
    "EWY", "GDX", "GOOGL", "GS", "HK0625", "KODEX200", "KORU", "MEDIATEK", "META",
    "MSFT", "MSTR", "MU", "NAVER", "NG", "NU", "NVDA", "OURA", "QQQ", "RDW",
    "RUM", "SAMSUNG", "SKHY", "SKHYNIX", "SNDK", "SOXL", "SOXS", "SPCX", "SPY",
    "TSLA", "VKTX", "VST", "WTI", "XAG", "XAU", "XPD", "XPT", "ZS",
}


def is_tradifi_symbol(symbol: str) -> bool:
    s = (symbol or "").upper()
    if s.count(":") >= 2:
        _ex, mt, sym_part = s.split(":", 2)
        if mt == "TRADIFI_PERPETUAL":
            return True
        s = sym_part
    for suffix in ("USDTM", "USDM", "USDT", "USDC", "BUSD", "_USDT", "-USD"):
        if s.endswith(suffix):
            s = s[: -len(suffix)]
            break
    if s in _TRADIFI_BASE_SET or s.startswith("SKHYNIX"):
        return True
    return False


def _connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    Path(db_path or DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path or DB_PATH), timeout=15.0)
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def ensure_stage_b_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS cf_stage_b_sources (
            venue_key TEXT, timeframe TEXT, quote_ms INTEGER, expiry_ms INTEGER, cost_bps REAL,
            PRIMARY KEY(venue_key,timeframe)
        );
        CREATE TABLE IF NOT EXISTS cf_multi_exchange_stage_b_signals (
            venue_key TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            exchange TEXT NOT NULL,
            symbol TEXT NOT NULL,
            candle_count INTEGER NOT NULL,
            last_candle_ts_ms INTEGER NOT NULL,
            last_close REAL NOT NULL,
            ema20 REAL,
            ema50 REAL,
            rsi14 REAL,
            macd_hist REAL,
            atr14 REAL,
            adx14 REAL,
            rvol20 REAL,
            bb_pos REAL,
            trend_structure TEXT,
            winning_strategy TEXT,
            direction TEXT NOT NULL,
            entry_price REAL,
            stop_loss REAL,
            take_profit_1 REAL,
            take_profit_2 REAL,
            planned_net_rr REAL,
            score REAL NOT NULL,
            qualification_status TEXT NOT NULL,
            blocking_reason TEXT NOT NULL,
            analyzed_at_utc TEXT NOT NULL,
            PRIMARY KEY (venue_key, timeframe)
        );
        """
    )


def _ema_series(arr: np.ndarray, span: int) -> np.ndarray:
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr, dtype=np.float64)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _trend_features_v2(h, l, c):
    import talib
    h, l, c = (np.ascontiguousarray(x, dtype=float) for x in (h, l, c))
    return (talib.EMA(c, 20), talib.EMA(c, 50), talib.MACD(c)[2],
            talib.RSI(c, 14), talib.ATR(h, l, c, 14), talib.ADX(h, l, c, 14))


def _compute_indicators(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, v: np.ndarray) -> dict[str, Any]:
    ema20_s, ema50_s, hist, rsi, atr, adx = _trend_features_v2(h, l, c)
    macd_hist, rsi14, atr14, adx14 = hist[-1], rsi[-1], atr[-1], adx[-1]
    rvol20 = float(v[-1] / max(1e-12, float(np.mean(v[-21:-1])))) if len(v) >= 21 else 1.0

    # Bollinger Band position (0 = lower, 0.5 = mid, 1 = upper)
    bb_mid = float(np.mean(c[-20:]))
    bb_std = float(np.std(c[-20:]))
    bb_pos = (float(c[-1]) - (bb_mid - 2.0 * bb_std)) / max(1e-12, 4.0 * bb_std)

    # Trend structure from recent 20-bar swings
    prev_h = float(np.max(h[-21:-10]))
    curr_h = float(np.max(h[-10:]))
    prev_l = float(np.min(l[-21:-10]))
    curr_l = float(np.min(l[-10:]))
    if curr_h > prev_h and curr_l > prev_l:
        structure = "BULLISH_HH_HL"
    elif curr_h < prev_h and curr_l < prev_l:
        structure = "BEARISH_LH_LL"
    else:
        structure = "RANGING_MIXED"

    # Breakout reference levels
    break_hi = float(np.max(h[-21:-1]))
    break_lo = float(np.min(l[-21:-1]))

    return {
        "last_close": float(c[-1]),
        "ema20": float(ema20_s[-1]),
        "ema50": float(ema50_s[-1]),
        "rsi14": float(rsi14),
        "macd_hist": float(macd_hist),
        "atr14": float(atr14),
        "adx14": float(adx14),
        "rvol20": float(rvol20),
        "bb_pos": float(bb_pos),
        "structure": structure,
        "break_hi": break_hi,
        "break_lo": break_lo,
    }


def _evaluate_strategies(ind: dict[str, Any]) -> tuple[str, str, float, str]:
    """Compete 4 causal strategies; return (winning_strategy, direction, score, reason)."""
    c = ind["last_close"]
    e20, e50 = ind["ema20"], ind["ema50"]
    rsi, macd, adx, rvol, bb = ind["rsi14"], ind["macd_hist"], ind["adx14"], ind["rvol20"], ind["bb_pos"]
    st = ind["structure"]

    candidates: list[tuple[str, str, float]] = []

    # 1. Trend Continuation
    if e20 > e50 and st == "BULLISH_HH_HL" and rsi >= 52.0 and rsi <= 72.0 and adx >= 20.0:
        score = min(95.0, 58.0 + (adx - 18.0) * 0.7 + max(0.0, (rvol - 1.0) * 8.0))
        candidates.append(("TREND_CONTINUATION_LONG", "BUY", score))
    elif e20 < e50 and st == "BEARISH_LH_LL" and rsi <= 48.0 and rsi >= 28.0 and adx >= 20.0:
        score = min(95.0, 58.0 + (adx - 18.0) * 0.7 + max(0.0, (rvol - 1.0) * 8.0))
        candidates.append(("TREND_CONTINUATION_SHORT", "SELL", score))

    # 2. Donchian 20-bar Breakout with volume confirmation
    if c >= ind["break_hi"] * 0.998 and rvol >= 1.25 and macd > 0:
        score = min(96.0, 62.0 + (rvol - 1.1) * 10.0)
        candidates.append(("BREAKOUT_LONG", "BUY", score))
    elif c <= ind["break_lo"] * 1.002 and rvol >= 1.25 and macd < 0:
        score = min(96.0, 62.0 + (rvol - 1.1) * 10.0)
        candidates.append(("BREAKOUT_SHORT", "SELL", score))

    # 3. EMA20 Pullback in Trend
    dist_e20 = abs(c - e20) / max(1e-12, c)
    if e20 > e50 and dist_e20 <= 0.008 and 46.0 <= rsi <= 60.0 and macd >= 0:
        candidates.append(("PULLBACK_LONG", "BUY", 60.0 + max(0.0, (0.008 - dist_e20) * 1200.0)))
    elif e20 < e50 and dist_e20 <= 0.008 and 40.0 <= rsi <= 54.0 and macd <= 0:
        candidates.append(("PULLBACK_SHORT", "SELL", 60.0 + max(0.0, (0.008 - dist_e20) * 1200.0)))

    # 4. Mean Reversion extremes (counter-trend only with strong BB stretch)
    if bb <= 0.05 and rsi <= 28.0:
        candidates.append(("MEAN_REVERSION_LONG", "BUY", 55.0 + (28.0 - rsi) * 0.8))
    elif bb >= 0.95 and rsi >= 72.0:
        candidates.append(("MEAN_REVERSION_SHORT", "SELL", 55.0 + (rsi - 72.0) * 0.8))

    if not candidates:
        return "NONE", "WAIT", 0.0, "NO_STRATEGY_TRIGGERED"

    buys = [x for x in candidates if x[1] == "BUY"]
    sells = [x for x in candidates if x[1] == "SELL"]
    if buys and sells:
        return "CONFLICT", "WAIT", 0.0, "CONFLICTING_SIGNALS"

    best = max(candidates, key=lambda x: x[2])
    return best[0], best[1], round(best[2], 2), "RESEARCH_ONLY_NOT_OOS_VALIDATED"


def _compute_trade_geometry(direction, entry, atr14, *, tick_size=None,
                            cost_bps=DEFAULT_COST_BPS_RT, inverse=False):
    """Linear contracts only. Reject off-grid fills instead of changing the fill."""
    from decimal import Decimal as D, DecimalException, ROUND_CEILING

    invalid = (None,) * 4
    if inverse or direction not in ("BUY", "SELL"):
        return invalid
    try:
        e, atr, tick, cost = (D(str(x)) for x in (entry, atr14, tick_size, cost_bps))
        if not all(x.is_finite() and x > 0 for x in (e, atr, tick, cost)) or e % tick:
            return invalid
        def up(x):
            return (x / tick).to_integral_value(rounding=ROUND_CEILING) * tick

        sign = 1 if direction == "BUY" else -1
        risk = up(max(D("1.5") * atr, e * D(".008")))
        fees = e * cost / 10000
        target = up(D("2.2") * risk)
        far = up(D("3.2") * risk)
        levels = (e - sign*risk, e + sign*target, e + sign*far)
        sl, first, second = map(float, levels)
        rr = (target - fees) / (risk + fees)
        if any(D(str(float(x))) != x or x <= 0 for x in (*levels, e)):
            return invalid
        if not sign*sl < sign*float(e) < sign*first < sign*second or rr < D(str(MIN_NET_RR)):
            return invalid
        return sl, first, second, float(rr)
    except (DecimalException, ValueError, OverflowError, TypeError):
        return invalid


def _binance_books():
    """Use exchange timestamps, never local receipt time, for book freshness."""
    import httpx
    try:
        with httpx.Client(base_url="https://fapi.binance.com", timeout=8) as client:
            specs = client.get("/fapi/v1/exchangeInfo").raise_for_status().json()["symbols"]
            ticks = {x["symbol"]: f["tickSize"] for x in specs
                     if x["status"] == "TRADING" and x["contractType"] == "PERPETUAL"
                     and x["quoteAsset"] == "USDT" and x.get("underlyingType") == "COIN"
                     for f in x["filters"] if f["filterType"] == "PRICE_FILTER"}
            books = client.get("/fapi/v1/ticker/bookTicker").raise_for_status().json()
            return {"BINANCE:PERPETUAL:" + b["symbol"]:
                    (ticks[b["symbol"]], float(b["bidPrice"]), float(b["askPrice"]), int(b["time"]))
                    for b in books if b["symbol"] in ticks}
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return {}


def _bybit_books():
    import httpx
    try:
        with httpx.Client(base_url="https://api.bybit.com/v5/market/", timeout=8) as client:
            specs = client.get("instruments-info?category=linear&limit=1000").raise_for_status().json()
            ticks = {x["symbol"]: x["priceFilter"]["tickSize"] for x in specs["result"]["list"]
                     if x["status"] == "Trading" and x["contractType"] == "LinearPerpetual"
                     and x["quoteCoin"] == "USDT" and x.get("symbolType") in ("", "crypto")
                     and not is_tradifi_symbol(x["symbol"])}
            data = client.get("tickers?category=linear").raise_for_status().json()
            return {"BYBIT:LINEARPERPETUAL:" + b["symbol"]:
                    (ticks[b["symbol"]], float(b["bid1Price"]), float(b["ask1Price"]), int(data["time"]))
                    for b in data["result"]["list"] if b["symbol"] in ticks
                    and b.get("bid1Price") and b.get("ask1Price")}
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return {}


def _linear_books():
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(_binance_books)
        return _bybit_books() | first.result()


def run_multi_exchange_stage_b_analysis(
    *,
    timeframe: str = "H1",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Analyze EVERY venue contract with persisted candles in `cf_multi_exchange_candles`."""
    t0 = time.perf_counter()
    tf = timeframe.upper()
    conn = _connect(db_path)
    now_ms = int(time.time()*1000)
    now_utc = datetime.now(UTC).isoformat()
    try:
        ensure_stage_b_schema(conn)
        rows = conn.execute(
            """
            SELECT venue_key, open_time_ms, open, high, low, close, volume
            FROM cf_multi_exchange_candles
            WHERE timeframe = ?
            ORDER BY venue_key ASC, open_time_ms ASC
            """,
            (tf,),
        ).fetchall()

        grouped: dict[str, list[tuple[int, float, float, float, float, float]]] = {}
        for vk, ts, o, h, l, c, v in rows:
            grouped.setdefault(vk, []).append((int(ts), float(o), float(h), float(l), float(c), float(v)))

        out_rows: list[tuple[Any, ...]] = []
        rejection_counts: Counter[str] = Counter()
        strategy_counts: Counter[str] = Counter()
        buy_count = sell_count = wait_count = insufficient = 0

        interval = {"M1":60000, "M5":300000, "M15":900000, "M30":1800000,
                    "H1":3600000, "H4":14400000, "D1":86400000}[tf]
        sources = []
        books = None
        for vk, bars in grouped.items():
            bars = [bar for bar in bars if bar[0] + interval <= now_ms]
            parts = vk.split(":", 2)
            ex = parts[0] if len(parts) >= 1 else "UNKNOWN"
            sym = parts[2] if len(parts) >= 3 else vk
            if len(bars) < MIN_CANDLES_REQUIRED:
                insufficient += 1
                rejection_counts["INSUFFICIENT_HISTORICAL_DATA"] += 1
                continue

            arr = np.array(bars, dtype=np.float64)
            ts_last = int(arr[-1, 0])
            if (not np.isfinite(arr).all() or np.any(arr[:,1:5] <= 0) or np.any(arr[:,5] < 0)
                    or np.any(arr[:,2] < np.maximum(arr[:,1], arr[:,4]))
                    or np.any(arr[:,3] > np.minimum(arr[:,1], arr[:,4]))
                    or np.any(np.diff(arr[:,0]) != interval)):
                rejection_counts["INVALID_OR_GAPPED_HISTORY"] += 1
                continue
            ind = _compute_indicators(arr[:, 1], arr[:, 2], arr[:, 3], arr[:, 4], arr[:, 5])
            strat, direction, score, reason = _evaluate_strategies(ind)

            sl = tp1 = tp2 = net_rr = None
            entry = ind["last_close"]
            tick = None
            costs = DEFAULT_COST_BPS_RT
            if now_ms - ts_last >= 2 * interval or ts_last % interval:
                direction, reason = "WAIT", "STALE_OR_MISALIGNED_CANDLE"
            elif direction != "WAIT":
                if books is None:
                    books = _linear_books()
                tick, bid, ask, source = books.get(vk, (None, 0, 0, 0))
                if not tick or not 0 < bid <= ask or not np.isfinite(ask):
                    direction, reason = "WAIT", "NO_VERIFIED_LINEAR_BOOK"
                elif not 0 <= time.time()*1000 - source <= 15000:
                    direction, reason = "WAIT", "STALE_QUOTE"
                else:
                    entry = ask if direction == "BUY" else bid
                    costs += 10000 * (ask - bid) / bid
            qual_status = "WAIT"
            if direction in ("BUY", "SELL"):
                sl, tp1, tp2, net_rr = _compute_trade_geometry(direction, entry, ind["atr14"], tick_size=tick, cost_bps=costs)
                if net_rr is None or net_rr < MIN_NET_RR:
                    direction = "WAIT"
                    reason = "INSUFFICIENT_NET_RR"
                    rejection_counts[reason] += 1
                    wait_count += 1
                else:
                    sources.append((vk, tf, source, min(source + 15000, ts_last + 2*interval), costs))
                    qual_status = "RESEARCH_ONLY_SIGNAL"
                    strategy_counts[strat] += 1
                    rejection_counts["RESEARCH_ONLY_NOT_OOS_VALIDATED"] += 1
                    if direction == "BUY":
                        buy_count += 1
                    else:
                        sell_count += 1
            else:
                rejection_counts[reason] += 1
                wait_count += 1

            out_rows.append((
                vk, tf, ex, sym, len(bars), ts_last, ind["last_close"],
                round(ind["ema20"], 6), round(ind["ema50"], 6), round(ind["rsi14"], 2),
                round(ind["macd_hist"], 6), ind["atr14"], round(ind["adx14"], 2),
                round(ind["rvol20"], 3), round(ind["bb_pos"], 3), ind["structure"],
                strat, direction, entry if direction in ("BUY", "SELL") else None,
                sl, tp1, tp2, net_rr, score, qual_status, reason, now_utc,
            ))

        conn.execute("DELETE FROM cf_stage_b_sources WHERE timeframe=?", (tf,))
        conn.executemany("INSERT INTO cf_stage_b_sources VALUES (?,?,?,?,?)", sources)
        # Invalidate previous plans even when a contract disappears or loses warmup.
        conn.execute("""UPDATE cf_multi_exchange_stage_b_signals SET direction='WAIT',
            entry_price=NULL, stop_loss=NULL, take_profit_1=NULL, take_profit_2=NULL,
            planned_net_rr=NULL, qualification_status='WAIT', blocking_reason='NOT_REFRESHED'
            WHERE timeframe=? AND direction IN ('BUY','SELL')""", (tf,))
        conn.executemany(
            """
            INSERT OR REPLACE INTO cf_multi_exchange_stage_b_signals
            (venue_key, timeframe, exchange, symbol, candle_count, last_candle_ts_ms, last_close,
             ema20, ema50, rsi14, macd_hist, atr14, adx14, rvol20, bb_pos, trend_structure,
             winning_strategy, direction, entry_price, stop_loss, take_profit_1, take_profit_2,
             planned_net_rr, score, qualification_status, blocking_reason, analyzed_at_utc)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            out_rows,
        )
        conn.commit()
    finally:
        conn.close()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "analyzer_version": ANALYZER_VERSION,
        "timeframe": tf,
        "verified_book_contracts": len(books or {}),
        "fresh_book_contracts": sum(0 <= time.time()*1000 - q[3] <= 15000 and 0 < q[1] <= q[2]
                                    for q in (books or {}).values()),
        "contracts_seen_in_candles": len(grouped),
        "insufficient_history": insufficient,
        "markets_analyzed": len(out_rows),
        "buy_research_signals": buy_count,
        "sell_research_signals": sell_count,
        "wait_decisions": wait_count,
        "qualified_manual_opportunities": 0,  # Strictly 0 until OOS + BSS + M18 pass
        "top_strategies": dict(strategy_counts.most_common(10)),
        "rejection_breakdown": dict(rejection_counts.most_common(15)),
        "elapsed_ms": elapsed_ms,
        "analyzed_at_utc": now_utc,
        "safety_lock": dict(SAFETY_LOCK),
    }


def get_top_multi_exchange_signals(
    *,
    limit: int = 20,
    direction: str | None = None,
    timeframe: str = "H1",
    crypto_only: bool = True,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    conn = _connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        ensure_stage_b_schema(conn)
        tf = timeframe.upper()
        conn.execute("""UPDATE cf_multi_exchange_stage_b_signals SET direction='WAIT',
            entry_price=NULL, stop_loss=NULL, take_profit_1=NULL, take_profit_2=NULL,
            planned_net_rr=NULL, qualification_status='WAIT', blocking_reason='EXPIRED'
            WHERE timeframe=? AND direction IN ('BUY','SELL') AND
            NOT EXISTS (SELECT 1 FROM cf_stage_b_sources q
              WHERE q.venue_key=cf_multi_exchange_stage_b_signals.venue_key AND q.timeframe=?
              AND ? BETWEEN q.quote_ms AND q.expiry_ms-1)""", (tf, tf, int(time.time()*1000)))
        conn.commit()
        totals = dict(
            conn.execute(
                """
                SELECT
                    COUNT(*) AS markets_analyzed,
                    SUM(CASE WHEN direction='BUY' THEN 1 ELSE 0 END) AS buy_signals,
                    SUM(CASE WHEN direction='SELL' THEN 1 ELSE 0 END) AS sell_signals,
                    SUM(CASE WHEN direction='WAIT' THEN 1 ELSE 0 END) AS wait_decisions
                FROM cf_multi_exchange_stage_b_signals WHERE timeframe = ?
                """,
                (tf,),
            ).fetchone()
        )
        reasons = dict(
            conn.execute(
                "SELECT blocking_reason, COUNT(*) FROM cf_multi_exchange_stage_b_signals "
                "WHERE timeframe = ? GROUP BY blocking_reason ORDER BY COUNT(*) DESC",
                (tf,),
            ).fetchall()
        )

        # Over-fetch slightly when filtering TradFi so returned top-N lists stay full
        fetch_cap = max(limit * 4, 200) if crypto_only else limit

        def _filter_rows(rows: list[dict[str, Any]], cap: int) -> list[dict[str, Any]]:
            if not crypto_only:
                return rows[:cap]
            out: list[dict[str, Any]] = []
            for r in rows:
                if is_tradifi_symbol(str(r.get("symbol") or "")):
                    continue
                out.append(r)
                if len(out) >= cap:
                    break
            return out

        def fetch_dir(d: str, lim: int) -> list[dict[str, Any]]:
            raw_rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT venue_key, exchange, symbol, timeframe, candle_count, last_close,
                           winning_strategy, direction, entry_price, stop_loss, take_profit_1, last_candle_ts_ms,
                           take_profit_2, planned_net_rr, score, rsi14, adx14, rvol20,
                           trend_structure, qualification_status, blocking_reason, analyzed_at_utc,
                           quote_ms, expiry_ms, cost_bps
                    FROM cf_multi_exchange_stage_b_signals LEFT JOIN cf_stage_b_sources USING(venue_key,timeframe)
                    WHERE timeframe = ? AND direction = ?
                    ORDER BY score DESC, planned_net_rr DESC
                    LIMIT ?
                    """,
                    (tf, d, max(lim * 4, 200) if crypto_only else lim),
                ).fetchall()
            ]
            return _filter_rows(raw_rows, lim)

        if direction and direction.upper() in ("BUY", "SELL", "WAIT"):
            selected = fetch_dir(direction.upper(), limit)
        else:
            raw_sel = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT venue_key, exchange, symbol, timeframe, candle_count, last_close,
                           winning_strategy, direction, entry_price, stop_loss, take_profit_1, last_candle_ts_ms,
                           take_profit_2, planned_net_rr, score, rsi14, adx14, rvol20,
                           trend_structure, qualification_status, blocking_reason, analyzed_at_utc,
                           quote_ms, expiry_ms, cost_bps
                    FROM cf_multi_exchange_stage_b_signals LEFT JOIN cf_stage_b_sources USING(venue_key,timeframe)
                    WHERE timeframe = ? AND direction IN ('BUY', 'SELL')
                    ORDER BY score DESC, planned_net_rr DESC
                    LIMIT ?
                    """,
                    (tf, fetch_cap),
                ).fetchall()
            ]
            selected = _filter_rows(raw_sel, limit)

        return {
            "analyzer_version": ANALYZER_VERSION,
            "timeframe": tf,
            "crypto_only": crypto_only,
            "summary": {
                "markets_analyzed": int(totals.get("markets_analyzed") or 0),
                "buy_research_signals": int(totals.get("buy_signals") or 0),
                "sell_research_signals": int(totals.get("sell_signals") or 0),
                "wait_decisions": int(totals.get("wait_decisions") or 0),
                "qualified_manual_opportunities": 0,
                "rejection_breakdown": reasons,
            },
            "top_opportunities": selected,
            "top_buy": fetch_dir("BUY", min(limit, 10)),
            "top_sell": fetch_dir("SELL", min(limit, 10)),
            "safety_lock": dict(SAFETY_LOCK),
        }
    finally:
        conn.close()
