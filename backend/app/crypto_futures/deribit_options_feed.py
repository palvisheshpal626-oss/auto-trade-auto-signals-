"""Live Crypto Options Chain Discovery & Greeks Validation via Deribit Public API (zero keys).

Fetches all active non-expired BTC & ETH options + bulk book summaries (bid, ask, mark, IV, OI, volume),
computes independent Black-Scholes Greeks via `crypto_options_engine.py`, and persists to SQLite.
"""
from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
import time
from typing import Any
import urllib.request

from app.core.universal_intelligence_engine import DB_PATH, SAFETY_LOCK
from app.crypto_futures.crypto_options_engine import price_european_option

OPTIONS_FEED_VERSION = "deribit-options-feed-v1.0.0"
HTTP_TIMEOUT = 15.0


def _get_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "AI-Trading-Terminal/1.0 (public-readonly)"})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_and_analyze_deribit_options(
    currencies: tuple[str, ...] = ("BTC", "ETH"),
    *,
    persist: bool = True,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Discover real live Deribit options chains and compute independent Black-Scholes Greeks."""
    t0 = time.perf_counter()
    now_ms = int(time.time() * 1000)
    now_iso = datetime.now(UTC).isoformat()
    all_rows: list[tuple[Any, ...]] = []
    per_currency: list[dict[str, Any]] = []
    sample_priced: list[dict[str, Any]] = []

    for cur in currencies:
        st = time.perf_counter()
        try:
            inst_d = _get_json(f"https://www.deribit.com/api/v2/public/get_instruments?currency={cur}&kind=option&expired=false")
            sum_d = _get_json(f"https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency={cur}&kind=option")
            insts = inst_d.get("result") or []
            sums = {str(s["instrument_name"]): s for s in (sum_d.get("result") or [])}
            priced_ok = 0

            for ins in insts:
                name = str(ins["instrument_name"])
                s_row = sums.get(name, {})
                strike = float(ins.get("strike") or 0.0)
                exp_ms = int(ins.get("expiration_timestamp") or 0)
                tte_days = max(0.01, (exp_ms - now_ms) / 86_400_000.0)
                opt_type = str(ins.get("option_type") or "").upper()
                spot = float(s_row.get("underlying_price") or 0.0)
                mark_iv = float(s_row.get("mark_iv") or 0.0) / 100.0
                bid = s_row.get("bid_price")
                ask = s_row.get("ask_price")
                mark = s_row.get("mark_price")
                oi = s_row.get("open_interest")
                vol = s_row.get("volume")
                delta = gamma = theta = vega = None

                if spot > 0 and strike > 0 and mark_iv > 0 and opt_type in ("CALL", "PUT"):
                    prem_usd = (float(mark) * spot) if mark is not None else None
                    g = price_european_option(
                        spot=spot,
                        strike=strike,
                        time_to_expiry_days=tte_days,
                        implied_vol=mark_iv,
                        option_type=opt_type,
                        market_premium=prem_usd,
                    )
                    delta = g["greeks"]["delta"]
                    gamma = g["greeks"]["gamma"]
                    theta = g["greeks"]["theta_per_day"]
                    vega = g["greeks"]["vega_per_1pct_iv"]
                    priced_ok += 1
                    if len(sample_priced) < 4 and oi and float(oi) > 10:
                        sample_priced.append({"instrument": name, "spot": round(spot, 2), "iv_pct": round(mark_iv * 100, 2), "oi": oi, "delta": delta, "theta_day": theta})

                all_rows.append((
                    f"DERIBIT:OPTION:{name}", "DERIBIT", cur, name, opt_type, strike, exp_ms,
                    round(tte_days, 2), spot, bid, ask, mark, round(mark_iv * 100.0, 2),
                    oi, vol, delta, gamma, theta, vega, now_iso,
                ))

            per_currency.append({
                "currency": cur,
                "status": "OK",
                "contracts": len(insts),
                "greeks_priced": priced_ok,
                "elapsed_ms": round((time.perf_counter() - st) * 1000.0, 1),
            })
        except Exception as exc:
            per_currency.append({
                "currency": cur,
                "status": "UNAVAILABLE",
                "contracts": 0,
                "greeks_priced": 0,
                "error": str(exc)[:140],
            })

    if persist and all_rows:
        conn = sqlite3.connect(str(db_path or DB_PATH), timeout=10.0)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS cf_live_options_chain (
                    venue_key TEXT PRIMARY KEY,
                    exchange TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    instrument_name TEXT NOT NULL,
                    option_type TEXT NOT NULL,
                    strike REAL NOT NULL,
                    expiration_ms INTEGER NOT NULL,
                    tte_days REAL NOT NULL,
                    underlying_price REAL,
                    bid REAL,
                    ask REAL,
                    mark_price REAL,
                    mark_iv_pct REAL,
                    open_interest REAL,
                    volume_24h REAL,
                    bs_delta REAL,
                    bs_gamma REAL,
                    bs_theta_day REAL,
                    bs_vega_1pct REAL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            conn.executemany(
                "INSERT INTO cf_live_options_chain VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(venue_key) DO UPDATE SET tte_days=excluded.tte_days, underlying_price=excluded.underlying_price, "
                "bid=excluded.bid, ask=excluded.ask, mark_price=excluded.mark_price, mark_iv_pct=excluded.mark_iv_pct, "
                "open_interest=excluded.open_interest, volume_24h=excluded.volume_24h, bs_delta=excluded.bs_delta, "
                "bs_gamma=excluded.bs_gamma, bs_theta_day=excluded.bs_theta_day, bs_vega_1pct=excluded.bs_vega_1pct, "
                "updated_at_utc=excluded.updated_at_utc",
                all_rows,
            )
            conn.commit()
        finally:
            conn.close()

    return {
        "feed_version": OPTIONS_FEED_VERSION,
        "total_options_contracts": len(all_rows),
        "per_currency": per_currency,
        "sample_high_oi_greeks": sample_priced,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "persisted": bool(persist and all_rows),
        "safety_lock": dict(SAFETY_LOCK),
    }
