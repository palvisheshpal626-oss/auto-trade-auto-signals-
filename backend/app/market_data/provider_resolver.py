"""Authoritative provider-aware candle & tick resolver shared across M01, M03-M08.

Prevents external Crypto/Forex symbols (e.g., 1INCHUSDT, BTCUSDT, ETHUSDT) from
silently routing to MT5 IPC, surfaces real HTTP/provider errors instead of empty
200 responses, and standardizes provenance metadata for every chart and overlay.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from app.market_data.models import SUPPORTED_TIMEFRAMES, DataValidityStatus, NormalizedCandle

EXTERNAL_PROVIDERS = frozenset(
    {
        "binance_spot_public",
        "binance_futures_public",
        "biquote_market_data",
    }
)
MT5_PROVIDER = "mt5_broker_terminal"
ALL_SUPPORTED_PROVIDERS = EXTERNAL_PROVIDERS | {MT5_PROVIDER}

PROVIDER_LABELS: dict[str, str] = {
    "binance_spot_public": "Binance Spot (Public REST/WS)",
    "binance_futures_public": "Binance USD-M Futures (Public REST)",
    "biquote_market_data": "biquote.io Market Data",
    "mt5_broker_terminal": "MT5 Broker Terminal",
}

_PROVIDER_MARKET_DEFAULTS: dict[str, str] = {
    "binance_spot_public": "CRYPTO_SPOT",
    "binance_futures_public": "CRYPTO_FUTURES",
    "biquote_market_data": "FOREX",
    "mt5_broker_terminal": "MT5_BROKER",
}

_PROVIDER_VOLUME_TYPES: dict[str, str] = {
    "binance_spot_public": "EXCHANGE_BASE",
    "binance_futures_public": "EXCHANGE_FUTURES_CONTRACTS",
    "biquote_market_data": "TICK_VOLUME",
    "mt5_broker_terminal": "TICK_VOLUME",
}


class ProviderDataError(Exception):
    """Structured upstream provider failure raised to API routes (never swallowed as 200 [])."""

    def __init__(
        self,
        *,
        provider: str,
        status_code: int,
        data_state: str,
        reason: str,
        symbol: str,
        timeframe: str | None = None,
    ) -> None:
        super().__init__(reason)
        self.provider = provider
        self.status_code = status_code
        self.data_state = data_state
        self.reason = reason
        self.symbol = symbol
        self.timeframe = timeframe

    def to_detail(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "data_state": self.data_state,
            "error": self.reason,
        }


def _lookup_external_instruments(services: Any, sym_up: str) -> tuple[str | None, str | None, str]:
    """Check cached MultiMarket discovered catalogs for exact symbol ownership."""
    di = getattr(services, "data_intelligence", None)
    mm = getattr(di, "multi_market", None) if di is not None else None
    if mm is None:
        return None, None, sym_up

    # Priority: Binance Spot -> Binance Futures -> biquote.io
    for group_key, prov_id, default_mkt in (
        ("CRYPTO_SPOT", "binance_spot_public", "CRYPTO_SPOT"),
        ("CRYPTO_FUTURES", "binance_futures_public", "CRYPTO_FUTURES"),
        ("FOREX_BIQUOTE", "biquote_market_data", "FOREX"),
    ):
        for rec in mm.instruments.get(group_key, []):
            orig = str(rec.get("original_symbol") or "").upper()
            norm = str(rec.get("normalized_symbol") or "").upper()
            if sym_up == orig or sym_up == norm:
                mkt = str(rec.get("market") or default_mkt).upper()
                return prov_id, mkt, str(rec.get("original_symbol") or sym_up)
    return None, None, sym_up


def _mt5_has_symbol(services: Any, symbol: str) -> bool:
    """Fast check against MT5 discovered catalog without forcing IPC for external crypto."""
    md = getattr(services, "market_data", None)
    syms = getattr(md, "symbols", None)
    if syms is None:
        return False
    catalog = getattr(syms, "_catalog", None) or {}
    if symbol in catalog:
        return True
    sym_up = symbol.upper()
    if sym_up in catalog:
        return True
    # Only query MT5 IPC when catalog is empty and symbol doesn't look like exchange-spot crypto
    if not catalog and not sym_up.endswith(("USDT", "USDC", "FDUSD", "BUSD")):
        try:
            return syms.get_symbol(symbol) is not None
        except Exception:
            return False
    return False


def resolve_instrument_provider(
    services: Any,
    symbol: str,
    *,
    provider: str | None = None,
    market: str | None = None,
) -> tuple[str, str, str, bool]:
    """Return (resolved_provider, resolved_market, original_symbol, is_explicit).

    Explicit providers are strictly honored with zero silent fallback to MT5.
    """
    sym_clean = symbol.strip()
    sym_up = sym_clean.upper()
    prov_req = (provider or "").strip().lower()
    mkt_req = (market or "").strip().upper()

    # 1. Explicit provider always wins strictly (no cross-provider silent fallback)
    if prov_req:
        if prov_req not in ALL_SUPPORTED_PROVIDERS:
            raise ProviderDataError(
                provider=prov_req,
                status_code=422,
                data_state="SYMBOL_UNSUPPORTED",
                reason=f"Unsupported provider '{provider}'. Valid: {sorted(ALL_SUPPORTED_PROVIDERS)}",
                symbol=sym_clean,
            )
        mkt_out = mkt_req or _PROVIDER_MARKET_DEFAULTS[prov_req]
        return prov_req, mkt_out, sym_clean if prov_req == MT5_PROVIDER else sym_up, True

    # 2. Explicit market category hint for external venues
    if mkt_req in ("CRYPTO_FUTURES", "CRYPTO_PERPETUAL"):
        return "binance_futures_public", "CRYPTO_FUTURES", sym_up, False
    if mkt_req == "CRYPTO_SPOT":
        return "binance_spot_public", "CRYPTO_SPOT", sym_up, False

    # 3. Authoritative registry lookup: check MT5 catalog for non-exchange symbols
    #    and MultiMarket external catalogs for Spot/Futures/biquote.
    ext_prov, ext_mkt, ext_orig = _lookup_external_instruments(services, sym_up)
    in_mt5 = _mt5_has_symbol(services, sym_clean)

    # If the user asks for an exchange pair like 1INCHUSDT, BTCUSDT, ETHUSDT (not in MT5)
    # route strictly to the registered external provider.
    if in_mt5 and mkt_req not in ("CRYPTO_SPOT", "CRYPTO_FUTURES", "CRYPTO_PERPETUAL"):
        # If market explicitly asks for biquote FOREX, prefer biquote when available
        if mkt_req == "FOREX" and ext_prov == "biquote_market_data":
            return ext_prov, ext_mkt or "FOREX", ext_orig, False
        return MT5_PROVIDER, mkt_req or "MT5_BROKER", sym_clean, False

    if ext_prov is not None:
        return ext_prov, mkt_req or ext_mkt or _PROVIDER_MARKET_DEFAULTS[ext_prov], ext_orig, False

    # 4. Safe heuristic only when catalog has not yet finished populating at cold start
    if sym_up.endswith(("USDT", "USDC", "FDUSD", "BUSD")):
        return "binance_spot_public", "CRYPTO_SPOT", sym_up, False
    if len(sym_up) == 6 and sym_up.isalpha():
        return "biquote_market_data", "FOREX", sym_up, False

    # 5. Last resort: if MT5 is connected check IPC once; if it's a broker-suffixed
    #    symbol (e.g., EURUSD.a) while MT5 is disconnected, route to mt5_broker_terminal
    #    so caller receives honest PROVIDER_DISCONNECTED rather than a spurious 404.
    md = getattr(services, "market_data", None)
    if md is not None and getattr(md, "symbols", None) is not None:
        try:
            if md.symbols.get_symbol(sym_clean) is not None:
                return MT5_PROVIDER, mkt_req or "MT5_BROKER", sym_clean, False
        except Exception:
            pass
    if "." in sym_clean and not sym_up.endswith(("USDT", "USDC", "FDUSD", "BUSD")):
        return MT5_PROVIDER, mkt_req or "MT5_BROKER", sym_clean, False

    raise ProviderDataError(
        provider="unresolved",
        status_code=404,
        data_state="SYMBOL_UNSUPPORTED",
        reason=f"Instrument '{sym_clean}' was not found in MT5 broker catalog or connected external registries.",
        symbol=sym_clean,
    )


def _compute_gaps(candles: list[NormalizedCandle], tf_sec: int) -> list[dict[str, Any]]:
    gaps: list[dict[str, Any]] = []
    for i in range(1, len(candles)):
        diff = (candles[i].timestamp_utc - candles[i - 1].timestamp_utc).total_seconds()
        if diff > tf_sec * 1.5:
            gaps.append(
                {
                    "from_utc": candles[i - 1].timestamp_utc.isoformat(),
                    "to_utc": candles[i].timestamp_utc.isoformat(),
                    "missing_seconds": int(diff - tf_sec),
                }
            )
    return gaps


def _validate_ohlc_candle(c: NormalizedCandle) -> bool:
    if c.open <= 0 or c.high <= 0 or c.low <= 0 or c.close <= 0:
        return False
    if c.high < max(c.open, c.close, c.low):
        return False
    if c.low > min(c.open, c.close, c.high):
        return False
    return True


def _is_fx_weekend_closed(now_utc: datetime | None = None) -> bool:
    try:
        from app.data_intelligence.multi_market import detect_fx_session

        return bool(detect_fx_session(now_utc)["market_closed_weekend"])
    except Exception:
        t = now_utc or datetime.now(UTC)
        wd = t.weekday()  # Mon=0 .. Sun=6
        return (wd == 4 and t.hour >= 22) or wd == 5 or (wd == 6 and t.hour < 21)


def _map_upstream_status(exc: Exception) -> tuple[int, str]:
    msg = str(exc)
    if "429" in msg or "418" in msg:
        return 429, "API_ERROR"
    if "400" in msg or "404" in msg or "Invalid symbol" in msg:
        return 404, "SYMBOL_UNSUPPORTED"
    return 502, "PROVIDER_DISCONNECTED" if ("Connect" in type(exc).__name__ or "Timeout" in type(exc).__name__) else "API_ERROR"


async def resolve_candles_async(
    services: Any,
    symbol: str,
    timeframe: str = "M15",
    count: int = 200,
    *,
    start_pos: int = 0,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Fetch, normalize, deduplicate, sort, and validate historical OHLCV candles."""
    tf_key = timeframe.upper()
    if tf_key not in SUPPORTED_TIMEFRAMES:
        raise ProviderDataError(
            provider=(provider or "unknown").lower(),
            status_code=422,
            data_state="SYMBOL_UNSUPPORTED",
            reason=f"Unsupported timeframe '{timeframe}'. Valid: {list(SUPPORTED_TIMEFRAMES.keys())}",
            symbol=symbol,
            timeframe=tf_key,
        )

    prov, mkt, orig_sym, _is_explicit = resolve_instrument_provider(
        services, symbol, provider=provider, market=market
    )
    tf_sec = SUPPORTED_TIMEFRAMES[tf_key].seconds
    now = datetime.now(UTC)

    if prov == MT5_PROVIDER:
        res = services.market_data.fetch_candles(
            broker_symbol=orig_sym,
            timeframe=tf_key,
            count=count,
            start_pos=start_pos,
            date_from=date_from,
            date_to=date_to,
        )
        valid: list[NormalizedCandle] = list(res.get("valid_candles") or [])
        rejected: list[NormalizedCandle] = list(res.get("rejected_candles") or [])
        gaps = list(res.get("gaps") or [])
        mt5_connected = bool(getattr(services.mt5, "is_connected", False))
        if not mt5_connected:
            try:
                hc = services.mt5.health_check()
                mt5_connected = hc.get("status") == "connected"
            except Exception:
                mt5_connected = False

        if valid:
            latest_dt = valid[-1].timestamp_utc
            age_sec = max(0.0, (now - latest_dt).total_seconds())
            is_crypto_cfd = any(k in orig_sym.upper() for k in ("BTC", "ETH", "SOL", "LTC", "XRP", "DOGE"))
            fx_closed = _is_fx_weekend_closed(now) and not is_crypto_cfd
            if fx_closed and age_sec > tf_sec * 2:
                d_state = "MARKET_CLOSED"
            elif age_sec > tf_sec * 3:
                d_state = "STALE_DATA"
            else:
                d_state = "HISTORICAL_DATA_READY"
            return {
                "symbol": orig_sym,
                "original_symbol": orig_sym,
                "timeframe": tf_key,
                "provider": prov,
                "provider_label": PROVIDER_LABELS[prov],
                "market": mkt,
                "volume_type": _PROVIDER_VOLUME_TYPES[prov],
                "data_state": d_state,
                "latest_timestamp_utc": latest_dt.isoformat(),
                "freshness_seconds": round(age_sec, 1),
                "execution_eligible": True,
                "valid_count": len(valid),
                "rejected_count": len(rejected),
                "gaps": gaps,
                "candles": valid,
                "rejected": rejected[:50],
                "error": None,
            }

        err_msg = (
            "MT5 terminal is disconnected; historical broker candles cannot be fetched."
            if not mt5_connected
            else f"No historical candles returned by MT5 broker for {orig_sym} ({tf_key})."
        )
        return {
            "symbol": orig_sym,
            "original_symbol": orig_sym,
            "timeframe": tf_key,
            "provider": prov,
            "provider_label": PROVIDER_LABELS[prov],
            "market": mkt,
            "volume_type": "UNAVAILABLE",
            "data_state": "PROVIDER_DISCONNECTED" if not mt5_connected else "NO_HISTORICAL_DATA",
            "latest_timestamp_utc": None,
            "freshness_seconds": None,
            "execution_eligible": False,
            "valid_count": 0,
            "rejected_count": len(rejected),
            "gaps": [],
            "candles": [],
            "rejected": rejected[:50],
            "error": err_msg,
        }

    # External providers (Binance Spot, Binance Futures, biquote.io)
    from app.data_intelligence.connectors import USER_AGENT
    from app.data_intelligence.multi_market import TF_TO_BINANCE

    di = getattr(services, "data_intelligence", None)
    if di is None or prov not in di.connectors:
        raise ProviderDataError(
            provider=prov,
            status_code=503,
            data_state="PROVIDER_DISCONNECTED",
            reason=f"External data provider '{prov}' is not initialized.",
            symbol=orig_sym,
            timeframe=tf_key,
        )

    tf_api = TF_TO_BINANCE.get(tf_key)
    if tf_api is None or (prov == "biquote_market_data" and tf_key == "W1"):
        supported = (
            [k for k in TF_TO_BINANCE.keys() if k != "W1"]
            if prov == "biquote_market_data"
            else list(TF_TO_BINANCE.keys())
        )
        raise ProviderDataError(
            provider=prov,
            status_code=422,
            data_state="SYMBOL_UNSUPPORTED",
            reason=f"Timeframe '{tf_key}' is not supported by provider '{prov}'. Supported: {supported}",
            symbol=orig_sym,
            timeframe=tf_key,
        )

    conn = di.connectors[prov]
    max_lim = 1000 if prov == "binance_spot_public" else 1500 if prov == "binance_futures_public" else 500
    lim = min(max(count, 1), max_lim)

    try:
        async with httpx.AsyncClient(
            timeout=15.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        ) as client:
            recs = await conn.fetch_candles(
                client, orig_sym, timeframe=tf_api, limit=lim, raise_on_error=True
            )
    except Exception as exc:
        http_code, d_state = _map_upstream_status(exc)
        raise ProviderDataError(
            provider=prov,
            status_code=http_code,
            data_state=d_state,
            reason=f"{prov} candle fetch failed for {orig_sym} ({tf_key}): {exc}",
            symbol=orig_sym,
            timeframe=tf_key,
        ) from exc

    by_ts: dict[str, NormalizedCandle] = {}
    rejected_ext: list[NormalizedCandle] = []
    v_type_out = _PROVIDER_VOLUME_TYPES[prov]
    for r in recs:
        p = r.payload
        ts = r.event_timestamp_utc
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        else:
            ts = ts.astimezone(UTC)
        v_type = str(p.get("volume_type") or "UNAVAILABLE")
        raw_vol = float(p.get("volume") or 0.0)
        cand = NormalizedCandle(
            broker_symbol=r.original_symbol,
            internal_symbol=r.normalized_symbol,
            timeframe=tf_key,
            timestamp_utc=ts,
            open=float(p["open"]),
            high=float(p["high"]),
            low=float(p["low"]),
            close=float(p["close"]),
            tick_volume=int(p.get("tick_volume") or raw_vol) if not v_type.startswith("EXCHANGE_") else 0,
            real_volume=int(round(raw_vol)) if v_type.startswith("EXCHANGE_") else None,
            data_source=prov,
            validity_status=DataValidityStatus.VALID,
        )
        if not _validate_ohlc_candle(cand):
            cand.validity_status = DataValidityStatus.INVALID_OHLC
            rejected_ext.append(cand)
            continue
        by_ts[ts.isoformat()] = cand

    ordered = sorted(by_ts.values(), key=lambda c: c.timestamp_utc)
    if len(ordered) > count and date_from is None and date_to is None:
        ordered = ordered[-count:]
    gaps = _compute_gaps(ordered, tf_sec)

    if not ordered:
        return {
            "symbol": orig_sym,
            "original_symbol": orig_sym,
            "timeframe": tf_key,
            "provider": prov,
            "provider_label": PROVIDER_LABELS[prov],
            "market": mkt,
            "volume_type": v_type_out,
            "data_state": "NO_HISTORICAL_DATA",
            "latest_timestamp_utc": None,
            "freshness_seconds": None,
            "execution_eligible": False,
            "valid_count": 0,
            "rejected_count": len(rejected_ext),
            "gaps": [],
            "candles": [],
            "rejected": rejected_ext[:50],
            "error": f"Provider '{prov}' returned zero valid candles for {orig_sym} ({tf_key}).",
        }

    latest_dt = ordered[-1].timestamp_utc
    age_sec = max(0.0, (now - latest_dt).total_seconds())
    fx_closed = prov == "biquote_market_data" and mkt == "FOREX" and _is_fx_weekend_closed(now)
    if fx_closed and age_sec > tf_sec * 2:
        d_state = "MARKET_CLOSED"
    elif age_sec > tf_sec * 3:
        d_state = "STALE_DATA"
    else:
        d_state = "HISTORICAL_DATA_READY"

    return {
        "symbol": orig_sym,
        "original_symbol": orig_sym,
        "timeframe": tf_key,
        "provider": prov,
        "provider_label": PROVIDER_LABELS[prov],
        "market": mkt,
        "volume_type": v_type_out,
        "data_state": d_state,
        "latest_timestamp_utc": latest_dt.isoformat(),
        "freshness_seconds": round(age_sec, 1),
        "execution_eligible": False,
        "valid_count": len(ordered),
        "rejected_count": len(rejected_ext),
        "gaps": gaps[:50],
        "candles": ordered,
        "rejected": rejected_ext[:50],
        "error": None,
    }


async def resolve_tick_async(
    services: Any,
    symbol: str,
    *,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Fetch latest normalized tick strictly from the resolved provider."""
    prov, mkt, orig_sym, _is_explicit = resolve_instrument_provider(
        services, symbol, provider=provider, market=market
    )
    now = datetime.now(UTC)

    if prov == MT5_PROVIDER:
        tick = await services.market_data.fetch_latest_tick(orig_sym)
        if tick is None:
            raise ProviderDataError(
                provider=prov,
                status_code=404,
                data_state="NO_HISTORICAL_DATA",
                reason=f"No MT5 tick available for '{orig_sym}'.",
                symbol=orig_sym,
            )
        fresh = tick.freshness_seconds
        is_crypto_cfd = any(k in orig_sym.upper() for k in ("BTC", "ETH", "SOL", "LTC", "XRP"))
        if _is_fx_weekend_closed(now) and not is_crypto_cfd and (fresh is None or fresh > 120.0):
            state = "MARKET_CLOSED"
        elif fresh is not None and fresh <= 30.0:
            state = "LIVE_UPDATING"
        else:
            state = "STALE_DATA"
        return {
            "provider": prov,
            "provider_label": PROVIDER_LABELS[prov],
            "market": mkt,
            "data_state": state,
            "transport": "WS_AND_REST",
            "execution_eligible": True,
            "tick": tick.model_dump(mode="json"),
        }

    from app.data_intelligence.connectors import USER_AGENT

    di = getattr(services, "data_intelligence", None)
    if di is None or prov not in di.connectors:
        raise ProviderDataError(
            provider=prov,
            status_code=503,
            data_state="PROVIDER_DISCONNECTED",
            reason=f"External provider '{prov}' is not initialized.",
            symbol=orig_sym,
        )

    conn = di.connectors[prov]
    try:
        async with httpx.AsyncClient(
            timeout=10.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        ) as client:
            rec = await conn.fetch_quote(client, orig_sym, raise_on_error=True)
    except Exception as exc:
        http_code, d_state = _map_upstream_status(exc)
        raise ProviderDataError(
            provider=prov,
            status_code=http_code,
            data_state=d_state,
            reason=f"{prov} tick fetch failed for {orig_sym}: {exc}",
            symbol=orig_sym,
        ) from exc

    if rec is None:
        raise ProviderDataError(
            provider=prov,
            status_code=404,
            data_state="NO_HISTORICAL_DATA",
            reason=f"No tick returned by '{prov}' for '{orig_sym}'.",
            symbol=orig_sym,
        )

    p = rec.payload
    age = max(0.0, (now - rec.event_timestamp_utc).total_seconds())
    m_state = str(p.get("market_state") or ("OPEN" if age <= 300 else "CLOSED")).upper()
    if m_state == "CLOSED":
        d_state = "MARKET_CLOSED"
    elif age <= 60:
        d_state = "LIVE_UPDATING"
    else:
        d_state = "STALE_DATA"

    mm = getattr(di, "multi_market", None)
    ws_hit = bool(
        prov == "binance_spot_public"
        and mm is not None
        and orig_sym in getattr(mm, "_ws_prices", {})
    )
    bid = p.get("bid")
    ask = p.get("ask")
    return {
        "provider": prov,
        "provider_label": PROVIDER_LABELS[prov],
        "market": p.get("market") or mkt,
        "data_state": d_state,
        "transport": "WS_AND_REST" if ws_hit else "REST_FALLBACK",
        "ws_instrument_streaming": ws_hit,
        "execution_eligible": False,
        "tick": {
            "broker_symbol": rec.original_symbol,
            "internal_symbol": rec.normalized_symbol,
            "bid": bid,
            "ask": ask,
            "last": p.get("last") if p.get("last") not in (None, 0, 0.0) else p.get("mid"),
            "mid_price": p.get("mid")
            or (((float(bid) + float(ask)) / 2.0) if (bid is not None and ask is not None) else None),
            "spread": p.get("spread")
            if p.get("spread") is not None
            else (round(float(ask) - float(bid), 8) if (bid is not None and ask is not None) else None),
            "volume": p.get("volume", 0.0),
            "volume_type": p.get("volume_type", _PROVIDER_VOLUME_TYPES[prov]),
            "broker_timestamp_utc": rec.event_timestamp_utc.isoformat(),
            "local_receipt_utc": now.isoformat(),
            "freshness_seconds": round(age, 1),
            "data_source": prov,
            "validity_status": "STALE" if d_state in ("STALE_DATA", "MARKET_CLOSED") else "VALID",
        },
    }
