"""M02 Multi-Market Scanner REST & WebSocket API Endpoints."""

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status

from app.core.container import ServiceContainer, get_services
from app.market_data.models import InstrumentCategory
from app.scanner.models import (
    ScannerFilterConfig,
    ScannerStatus,
    WatchlistCreate,
    WatchlistUpdate,
)

router = APIRouter()
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


@router.get("/api/v1/scanner/status", tags=["Scanner"])
async def scanner_status(services: ServicesDep) -> dict[str, Any]:
    """Return scanner scheduler state and latest cycle metrics."""
    return {
        "metrics": services.scanner.metrics.model_dump(mode="json"),
        "active_ws_subscribers": len(services.scanner._subscribers),
        "redis": await services.redis.health_check(),
    }


@router.get("/api/v1/scanner/overview", tags=["Scanner"])
async def scanner_overview(services: ServicesDep) -> dict[str, Any]:
    """Return high-level counts of active, stale, wide-spread, closed, and untradeable markets."""
    return services.scanner.get_overview().model_dump(mode="json")


@router.get("/api/v1/scanner/audit-summary", tags=["Scanner"])
async def scanner_audit_summary(services: ServicesDep) -> dict[str, Any]:
    """Authoritative SQLite-backed multi-provider audit summary across M02, patterns, signals & opportunities."""
    m02_ov = services.scanner.get_overview().model_dump(mode="json")
    rollups = services.scanner.persistence.get_provider_rollups_from_db()
    recent_cycles = services.scanner.persistence.get_recent_cycles(limit=25)
    mt5_tick_cycles = [c for c in recent_cycles if c.get("provider_id") == "mt5_broker_terminal_ticks"]
    di = getattr(services, "data_intelligence", None)
    mm_ov = di.multi_market.get_overview() if (di is not None and hasattr(di, "multi_market")) else {}

    for r in rollups:
        if r.get("provider") == "mt5_broker_terminal" and int(r.get("total_scanned") or 0) == 0:
            r["failed"] = int(m02_ov.get("data_failed_count") or 0)
            r["total_available"] = int(r.get("total_available") or m02_ov.get("total_discovered") or 0)

    pat_stats: dict[str, Any] = {}
    sig_stats: dict[str, Any] = {"total": 0, "buy": 0, "sell": 0, "wait": 0, "active": 0, "rejected": 0, "expired": 0}
    opp_total = 0
    try:
        conn = services.sqlite._connect()
        try:
            pat_row = conn.execute(
                """
                SELECT COUNT(*) AS detected,
                       COUNT(DISTINCT provider || ':' || instrument) AS scanned_pairs,
                       SUM(CASE WHEN direction='BULLISH' THEN 1 ELSE 0 END) AS bullish,
                       SUM(CASE WHEN direction='BEARISH' THEN 1 ELSE 0 END) AS bearish,
                       SUM(CASE WHEN confirmation_status='CONFIRMED' THEN 1 ELSE 0 END) AS confirmed,
                       SUM(CASE WHEN confirmation_status='UNCONFIRMED' THEN 1 ELSE 0 END) AS unconfirmed,
                       SUM(CASE WHEN confirmation_status='INVALIDATED' THEN 1 ELSE 0 END) AS invalidated,
                       SUM(CASE WHEN stale_data=1 THEN 1 ELSE 0 END) AS stale_rows
                FROM mm_detected_patterns;
                """
            ).fetchone()
            if pat_row:
                pat_stats = {
                    "total_supported": int((mm_ov.get("totals") or {}).get("total_supported_instruments") or m02_ov.get("total_discovered") or 0),
                    "instruments_scanned": int(pat_row["scanned_pairs"] or 0),
                    "patterns_detected": int(pat_row["detected"] or 0),
                    "bullish_patterns": int(pat_row["bullish"] or 0),
                    "bearish_patterns": int(pat_row["bearish"] or 0),
                    "confirmed_patterns": int(pat_row["confirmed"] or 0),
                    "unconfirmed_patterns": int(pat_row["unconfirmed"] or 0),
                    "invalidated_patterns": int(pat_row["invalidated"] or 0),
                    "stale_patterns": int(pat_row["stale_rows"] or 0),
                }
            sig_row = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN direction='BUY' THEN 1 ELSE 0 END) AS buy_n,
                       SUM(CASE WHEN direction='SELL' THEN 1 ELSE 0 END) AS sell_n,
                       SUM(CASE WHEN direction='WAIT' THEN 1 ELSE 0 END) AS wait_n,
                       SUM(CASE WHEN lifecycle_state IN ('ACTIVE','SIGNAL_GENERATED','WAITING_FOR_CONFIRMATION','VALIDATED') THEN 1 ELSE 0 END) AS active_n,
                       SUM(CASE WHEN lifecycle_state='REJECTED' OR final_decision='REJECTED' THEN 1 ELSE 0 END) AS rej_n,
                       SUM(CASE WHEN lifecycle_state='EXPIRED' THEN 1 ELSE 0 END) AS exp_n
                FROM mm_unified_signals;
                """
            ).fetchone()
            if sig_row:
                sig_stats = {
                    "total": int(sig_row["total"] or 0),
                    "buy": int(sig_row["buy_n"] or 0),
                    "sell": int(sig_row["sell_n"] or 0),
                    "wait": int(sig_row["wait_n"] or 0),
                    "active": int(sig_row["active_n"] or 0),
                    "rejected": int(sig_row["rej_n"] or 0),
                    "expired": int(sig_row["exp_n"] or 0),
                }
            opp_total = int(conn.execute("SELECT COUNT(*) FROM mm_opportunities;").fetchone()[0] or 0)
        finally:
            conn.close()
    except Exception:
        pass

    return {
        "source": "SQLITE_AUTHORITATIVE",
        "m02_mt5_scanner": m02_ov,
        "m02_recent_cycles": recent_cycles,
        "m02_recent_tick_sweeps": mt5_tick_cycles[:5],
        "multi_market_groups": rollups,
        "multi_market_totals": {
            **(mm_ov.get("totals") or {}),
            "ta_analyzed_total": sum(int(x.get("persisted_ta_ok") or 0) for x in rollups),
            "mtf_analyzed_total": sum(int(x.get("persisted_mtf_ok") or 0) for x in rollups),
            "patterns_persisted_total": pat_stats.get("patterns_detected", 0),
            "signals_persisted_total": sig_stats.get("total", 0),
            "signals_rejected_total": sig_stats.get("rejected", 0),
            "ranked_opportunities_total": opp_total,
        },
        "pattern_scanner": pat_stats,
        "signal_engine": sig_stats,
        "websocket": mm_ov.get("websocket", {}),
    }


@router.get("/api/v1/scanner/cycles", tags=["Scanner"])
async def list_scanner_cycles(
    services: ServicesDep,
    provider: str | None = None,
    limit: int = Query(default=30, ge=1, le=200),
) -> dict[str, Any]:
    """Return persistent M02 multi-provider scan cycle history from SQLite."""
    items = services.scanner.persistence.get_recent_cycles(provider_id=provider, limit=limit)
    return {"total": len(items), "cycles": items}


@router.get("/api/v1/scanner/symbols", tags=["Scanner"])
async def scanner_symbols(
    services: ServicesDep,
    category: str | None = None,
    provider: str | None = None,
    market: str | None = None,
    data_state: str | None = None,
    scanner_status_filter: Annotated[ScannerStatus | None, Query(alias="status")] = None,
    min_spread: float | None = None,
    max_spread: float | None = None,
    max_freshness: float | None = None,
    min_volatility: float | None = None,
    search: str | None = None,
    watchlist_id: str | None = None,
    sort_by: str = Query(default="rank", pattern="^(rank|symbol|activity|volatility)$"),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Return filtered and sorted multi-provider scanner snapshots."""
    cat_enum: InstrumentCategory | None = None
    mkt_eff = market
    if category:
        cu = category.strip().upper()
        if cu in ("CRYPTO_SPOT", "CRYPTO_FUTURES", "CRYPTO_PERPETUAL"):
            mkt_eff = "CRYPTO_FUTURES" if "FUT" in cu or "PERP" in cu else "CRYPTO_SPOT"
        else:
            try:
                cat_enum = InstrumentCategory(cu)
            except ValueError:
                mkt_eff = cu
    total, items = services.scanner.query_snapshots(
        category=cat_enum,
        provider=provider,
        market=mkt_eff,
        data_state=data_state,
        status=scanner_status_filter,
        min_spread=min_spread,
        max_spread=max_spread,
        max_freshness=max_freshness,
        min_volatility=min_volatility,
        search=search,
        watchlist_id=watchlist_id,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [s.model_dump(mode="json") for s in items],
    }


@router.get("/api/v1/scanner/symbols/{symbol}", tags=["Scanner"])
async def scanner_symbol_detail(
    symbol: str,
    services: ServicesDep,
    provider: str | None = None,
) -> dict[str, Any]:
    """Return detailed scanner snapshot, persisted analysis, indicators, patterns, and signals."""
    snap = services.scanner.get_symbol_snapshot(symbol, provider=provider)
    detail = services.scanner.get_symbol_detail(symbol, provider=provider)
    if snap is None and detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Symbol '{symbol}' not found in scanner snapshots.",
        )
    tfs = services.scanner.get_timeframe_availability(symbol)
    return {
        "snapshot": snap.model_dump(mode="json") if snap is not None else (detail.get("snapshot") if detail else None),
        "detail": detail,
        "timeframes": [t.model_dump(mode="json") for t in tfs],
    }


@router.get("/api/v1/scanner/ranked", tags=["Scanner"])
async def scanner_ranked(
    services: ServicesDep,
    tradable_only: bool = False,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Return globally ranked watchlist with optional tradable-only filter."""
    total, items = services.scanner.query_snapshots(sort_by="rank", limit=500, offset=0)
    if tradable_only:
        items = [s for s in items if s.is_tradable]
        total = len(items)
    page = items[offset : offset + limit]
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [s.model_dump(mode="json") for s in page],
    }


@router.get("/api/v1/scanner/forex", tags=["Scanner"])
async def scanner_forex(
    services: ServicesDep,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Return ranked Forex instruments."""
    total, items = services.scanner.query_snapshots(
        category=InstrumentCategory.FOREX, limit=limit, offset=offset
    )
    return {"total": total, "items": [s.model_dump(mode="json") for s in items]}


@router.get("/api/v1/scanner/crypto", tags=["Scanner"])
async def scanner_crypto(
    services: ServicesDep,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Return ranked broker-supported Crypto instruments."""
    total, items = services.scanner.query_snapshots(
        category=InstrumentCategory.CRYPTO, limit=limit, offset=offset
    )
    return {"total": total, "items": [s.model_dump(mode="json") for s in items]}


@router.get("/api/v1/scanner/watchlists", tags=["Scanner"])
async def list_watchlists(services: ServicesDep) -> dict[str, Any]:
    """List default and custom watchlists."""
    return {
        "watchlists": [w.model_dump(mode="json") for w in services.scanner.watchlists.list_all()]
    }


@router.post("/api/v1/scanner/watchlists", status_code=201, tags=["Scanner"])
async def create_watchlist(payload: WatchlistCreate, services: ServicesDep) -> dict[str, Any]:
    """Create a persistent custom watchlist."""
    wl = services.scanner.watchlists.create(payload)
    return {"watchlist": wl.model_dump(mode="json")}


@router.put("/api/v1/scanner/watchlists/{watchlist_id}", tags=["Scanner"])
async def update_watchlist(
    watchlist_id: str, payload: WatchlistUpdate, services: ServicesDep
) -> dict[str, Any]:
    """Update a watchlist's name, symbols, or pinned instruments."""
    wl = services.scanner.watchlists.update(watchlist_id, payload)
    if wl is None:
        raise HTTPException(status_code=404, detail=f"Watchlist '{watchlist_id}' not found.")
    return {"watchlist": wl.model_dump(mode="json")}


@router.delete("/api/v1/scanner/watchlists/{watchlist_id}", tags=["Scanner"])
async def delete_watchlist(watchlist_id: str, services: ServicesDep) -> dict[str, Any]:
    """Delete a custom watchlist (default watchlists cannot be deleted)."""
    ok = services.scanner.watchlists.delete(watchlist_id)
    if not ok:
        raise HTTPException(
            status_code=404,
            detail=f"Watchlist '{watchlist_id}' not found or is a protected default watchlist.",
        )
    return {"deleted": True, "id": watchlist_id}


@router.post("/api/v1/scanner/scan", tags=["Scanner"])
async def trigger_manual_scan(
    services: ServicesDep,
    provider: str | None = None,
    category: str | None = None,
    analyze: bool = True,
    timeframes: str = Query(default="M15,H1,H4,D1"),
    max_per_provider: int = Query(default=8, ge=1, le=50),
    symbols: str | None = None,
) -> dict[str, Any]:
    """Trigger an immediate M02 scan cycle (supports multi-provider analysis and Crypto/provider filters)."""
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    if analyze:
        prov_list = [p.strip() for p in provider.split(",") if p.strip()] if provider else None
        tf_tuple = tuple(t.strip().upper() for t in timeframes.split(",") if t.strip()) or ("M15", "H1", "H4", "D1")
        sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()] if symbols else None
        res = await services.scanner.run_multi_provider_analysis(
            providers=prov_list,
            category_filter=category,
            timeframes=tf_tuple,
            max_per_provider=max_per_provider,
            symbols_override=sym_list,
        )
        total_scanned = sum(int(c.get("scanned_count") or 0) for c in res["cycles"])
        total_ta = sum(int(c.get("ta_analyzed_count") or 0) for c in res["cycles"])
        summary = f"M02 multi-provider scan complete: {total_scanned} scanned, {total_ta} TA-analyzed, {res['opportunities_ranked']} ranked."
        record_task_event(
            task_id=f"scan-man-{uuid4().hex[:6]}",
            task_type="SCAN",
            source_module="M02",
            action_name="M02 Multi-Provider Scanner",
            symbol=None,
            stage="COMPLETED",
            status="COMPLETED",
            result_summary=summary,
            speak_text=summary,
            speak_text_en=summary,
            priority=SpeechPriority.HIGH,
            cooldown_sec=0.0,
        )
        return {"scanned": total_scanned, "ta_analyzed": total_ta, **res}

    ranked = await services.scanner.run_scan_cycle(refresh_registry=True)
    top = ranked[0].broker_symbol if ranked else None
    summary = f"Manual MT5 tick sweep complete: {len(ranked)} instruments scanned."
    record_task_event(
        task_id=f"scan-man-{uuid4().hex[:6]}",
        task_type="SCAN",
        source_module="M02",
        action_name="M02 Market Scanner",
        symbol=top,
        stage="COMPLETED",
        status="COMPLETED",
        result_summary=summary,
        speak_text=summary,
        speak_text_en=summary,
        priority=SpeechPriority.HIGH,
        cooldown_sec=0.0,
    )
    return {"scanned": len(ranked)}


@router.post("/api/v1/scanner/scan-all-signals", tags=["Scanner"])
async def scan_all_markets_signals(
    services: ServicesDep,
    timeframe: str = "M15",
    max_symbols: int = Query(default=120, ge=1, le=250),
) -> dict[str, Any]:
    """Module 3+4: Scan 100-200+ broker instruments and synthesize BUY/SELL/WAIT signals."""
    from datetime import UTC, datetime, timedelta

    _, ranked = services.scanner.query_snapshots(limit=max_symbols)
    if not ranked:
        ranked = await services.scanner.run_scan_cycle(refresh_registry=True)
        ranked = ranked[:max_symbols]

    signals: list[dict[str, Any]] = []
    tf_up = timeframe.upper()
    now = datetime.now(UTC)

    for snap in ranked:
        sym = snap.broker_symbol
        prov = snap.provider or "mt5_broker_terminal"
        mkt = snap.market or "MT5_BROKER"
        if snap.signal_id:
            signals.append(
                {
                    "symbol": sym,
                    "provider": prov,
                    "market": mkt,
                    "direction": snap.signal_direction,
                    "lifecycle": snap.signal_lifecycle,
                    "signal_id": snap.signal_id,
                    "timeframe": tf_up,
                    "strategy": "VOL_EXPANSION_BREAKOUT" if (prov == "mt5_broker_terminal" and sym.upper().startswith("XAUUSD") and tf_up == "H1") else "MULTI_TIMEFRAME_CONFLUENCE_ANALYTICAL",
                    "regime": snap.market_regime,
                    "mtf_agreement": snap.mtf_agreement,
                    "patterns_count": snap.patterns_count,
                    "execution_eligible": False,
                    "rejection_reasons": snap.signal_rejection_reasons or snap.rejection_reasons,
                    "data_timestamp": snap.latest_candle_utc.isoformat() if snap.latest_candle_utc else now.isoformat(),
                    "expires_at_utc": (now + timedelta(minutes=15)).isoformat(),
                }
            )
            continue
        if not snap.is_tradable:
            continue
        candles = services.chart_ta.get_candles(sym, tf_up, count=100)
        if len(candles) < 30:
            continue
        closes = [c.close for c in candles]
        sma20 = sum(closes[-20:]) / 20.0
        sma50 = sum(closes[-50:]) / min(len(closes), 50)
        last_px = closes[-1]
        atr = max(sum(c.high - c.low for c in candles[-14:]) / 14.0, last_px * 0.001)

        if last_px > sma20 > sma50:
            direction = "BUY"
            sl = round(last_px - 1.5 * atr, 5)
            tp = round(last_px + 2.5 * atr, 5)
            evidence = [f"Close {last_px:.5f} > SMA20 {sma20:.5f} > SMA50 {sma50:.5f}"]
            conflicts = []
        elif last_px < sma20 < sma50:
            direction = "SELL"
            sl = round(last_px + 1.5 * atr, 5)
            tp = round(last_px - 2.5 * atr, 5)
            evidence = [f"Close {last_px:.5f} < SMA20 {sma20:.5f} < SMA50 {sma50:.5f}"]
            conflicts = []
        else:
            direction = "WAIT"
            sl = round(last_px - 1.5 * atr, 5)
            tp = round(last_px + 2.5 * atr, 5)
            evidence = []
            conflicts = ["Price/SMA20/SMA50 mixed alignment"]

        signals.append(
            {
                "symbol": sym,
                "direction": direction,
                "entry_zone": round(last_px, 5),
                "stop_loss": sl,
                "take_profit": tp,
                "risk_to_reward": 1.67,
                "timeframe": tf_up,
                "strategy": "MTF_TREND_CONFLUENCE",
                "supporting_evidence": evidence,
                "conflicting_evidence": conflicts,
                "data_timestamp": candles[-1].timestamp_utc.isoformat(),
                "expires_at_utc": (now + timedelta(minutes=15)).isoformat(),
            }
        )

    buys = sum(1 for s in signals if s["direction"] == "BUY")
    sells = sum(1 for s in signals if s["direction"] == "SELL")
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    summary = f"Scanned {len(ranked)} instruments on {tf_up}: {len(signals)} signals ({buys} BUY, {sells} SELL)."
    record_task_event(
        task_id=f"scan-sig-{uuid4().hex[:6]}",
        task_type="SCAN",
        source_module="M02/M04",
        action_name=f"Scanner All-Signals ({tf_up})",
        timeframe=tf_up,
        stage="COMPLETED",
        status="COMPLETED",
        result_summary=summary,
        speak_text=f"Market scanner complete. {len(ranked)} instruments check hue, {buys} BUY aur {sells} SELL signals mile.",
        speak_text_en=summary,
        priority=SpeechPriority.HIGH,
        cooldown_sec=0.0,
    )
    return {
        "scanned_count": len(ranked),
        "signals_count": len(signals),
        "buy_count": buys,
        "sell_count": sells,
        "wait_count": sum(1 for s in signals if s["direction"] == "WAIT"),
        "signals": signals,
    }


@router.get("/api/v1/scanner/filters", tags=["Scanner"])
async def get_scanner_filters(services: ServicesDep) -> dict[str, Any]:
    """Return active scanner filter thresholds."""
    return {"filters": services.scanner.filter_config.model_dump(mode="json")}


@router.put("/api/v1/scanner/filters", tags=["Scanner"])
async def update_scanner_filters(
    payload: ScannerFilterConfig, services: ServicesDep
) -> dict[str, Any]:
    """Update scanner filter thresholds dynamically."""
    updated = services.scanner.update_filters(payload)
    return {"filters": updated.model_dump(mode="json")}


@router.get("/api/v1/scanner/performance", tags=["Scanner"])
async def get_scanner_performance(services: ServicesDep) -> dict[str, Any]:
    """Return scanner cycle timing and throughput metrics."""
    return {"metrics": services.scanner.metrics.model_dump(mode="json")}


@router.get("/api/v1/scanner/data-quality", tags=["Scanner"])
async def get_scanner_data_quality(services: ServicesDep) -> dict[str, Any]:
    """Return data quality breakdown and rejected instrument reasons."""
    _, items = services.scanner.query_snapshots(limit=500, offset=0)
    rejected = [
        {
            "symbol": s.broker_symbol,
            "status": s.scanner_status.value,
            "reasons": s.rejection_reasons,
        }
        for s in items
        if not s.is_tradable
    ]
    return {
        "overview": services.scanner.get_overview().model_dump(mode="json"),
        "rejected_count": len(rejected),
        "rejected": rejected[:100],
    }


@router.get("/api/v1/scanner/patterns", tags=["Scanner"])
async def list_detected_patterns(
    services: ServicesDep,
    market: str | None = None,
    provider: str | None = None,
    pattern_category: str | None = None,
    direction: str | None = None,
    timeframe: str | None = None,
    confirmation: str | None = None,
    min_strength: float = Query(default=0.0, ge=0.0, le=1.0),
    search: str | None = None,
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    """Query automated chart, candlestick, price-action, and SMC pattern detections (SQLite-authoritative)."""
    import json as _json

    clauses: list[str] = []
    params: list[Any] = []
    if market and market.upper() != "ALL":
        mq = market.upper()
        if mq == "CRYPTO":
            clauses.append("UPPER(market) LIKE 'CRYPTO%'")
        else:
            clauses.append("UPPER(market) = ?")
            params.append(mq)
    if provider and provider.upper() != "ALL":
        clauses.append("provider = ?")
        params.append(provider)
    if pattern_category and pattern_category.upper() != "ALL":
        clauses.append("UPPER(pattern_category) = ?")
        params.append(pattern_category.upper())
    if direction and direction.upper() != "ALL":
        clauses.append("UPPER(direction) = ?")
        params.append(direction.upper())
    if timeframe and timeframe.upper() != "ALL":
        clauses.append("UPPER(timeframe) = ?")
        params.append(timeframe.upper())
    if confirmation and confirmation.upper() != "ALL":
        clauses.append("UPPER(confirmation_status) = ?")
        params.append(confirmation.upper())
    if min_strength > 0:
        clauses.append("strength >= ?")
        params.append(min_strength)
    if search:
        sq = f"%{search.strip().upper()}%"
        clauses.append("(UPPER(instrument) LIKE ? OR UPPER(pattern_name) LIKE ?)")
        params.extend([sq, sq])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    conn = services.sqlite._connect()
    try:
        rows = conn.execute(
            f"SELECT payload_json, detected_at_utc FROM mm_detected_patterns {where} ORDER BY detected_at_utc DESC LIMIT ?;",
            (*params, limit),
        ).fetchall()
        total_n = int(conn.execute(f"SELECT COUNT(*) FROM mm_detected_patterns {where};", tuple(params)).fetchone()[0] or 0)
        st_row = conn.execute(
            """
            SELECT COUNT(*) AS detected,
                   COUNT(DISTINCT provider || ':' || instrument) AS scanned,
                   SUM(CASE WHEN direction='BULLISH' THEN 1 ELSE 0 END) AS bull,
                   SUM(CASE WHEN direction='BEARISH' THEN 1 ELSE 0 END) AS bear,
                   SUM(CASE WHEN confirmation_status='CONFIRMED' THEN 1 ELSE 0 END) AS conf,
                   SUM(CASE WHEN confirmation_status='UNCONFIRMED' THEN 1 ELSE 0 END) AS unconf,
                   SUM(CASE WHEN confirmation_status='INVALIDATED' THEN 1 ELSE 0 END) AS inval,
                   SUM(CASE WHEN stale_data=1 THEN 1 ELSE 0 END) AS stale
            FROM mm_detected_patterns;
            """
        ).fetchone()
    finally:
        conn.close()
    pats = []
    for r in rows:
        try:
            pats.append(_json.loads(r["payload_json"]))
        except Exception:
            continue
    return {
        "stats": {
            "total_supported": int(services.scanner.get_overview().total_discovered or 0),
            "instruments_scanned": int(st_row["scanned"] or 0) if st_row else 0,
            "patterns_detected": int(st_row["detected"] or 0) if st_row else 0,
            "bullish_patterns": int(st_row["bull"] or 0) if st_row else 0,
            "bearish_patterns": int(st_row["bear"] or 0) if st_row else 0,
            "confirmed_patterns": int(st_row["conf"] or 0) if st_row else 0,
            "unconfirmed_patterns": int(st_row["unconf"] or 0) if st_row else 0,
            "invalidated_patterns": int(st_row["inval"] or 0) if st_row else 0,
            "stale_instruments": int(st_row["stale"] or 0) if st_row else 0,
        },
        "total": total_n,
        "patterns": pats,
    }


@router.post("/api/v1/scanner/patterns/scan", tags=["Scanner"])
async def run_pattern_scan(
    services: ServicesDep,
    timeframes: str = Query(default="M15,H1,H4"),
) -> dict[str, Any]:
    """Run live read-only automated pattern scan across Crypto Spot/Futures, Forex & MT5."""
    ps = getattr(services, "pattern_scanner", None)
    if ps is None:
        raise HTTPException(status_code=503, detail="MultiMarketPatternScanner not initialized")
    tfs = tuple(t.strip().upper() for t in timeframes.split(",") if t.strip()) or ("M15", "H1", "H4")
    res = await ps.scan_universe(timeframes=tfs)
    se = getattr(services, "signal_engine", None)
    if se is not None:
        sig_res = await se.generate_from_multi_market(run_pattern_scan=False)
        res["signals"] = sig_res
    return res


@router.get("/api/v1/scanner/patterns/{symbol}", tags=["Scanner"])
async def get_symbol_patterns(
    symbol: str,
    services: ServicesDep,
    timeframe: str | None = None,
    provider: str | None = None,
) -> dict[str, Any]:
    """Return detected patterns and chart overlay lines for a specific instrument."""
    ps = getattr(services, "pattern_scanner", None)
    if ps is None:
        return {"symbol": symbol.upper(), "total": 0, "patterns": [], "overlay_lines": []}
    res = ps.query(search=symbol.upper(), timeframe=timeframe, provider=provider, limit=50)
    exact = [p for p in res["patterns"] if p["instrument"].upper() == symbol.upper()]
    overlays: list[dict[str, Any]] = []
    for p in exact[:6]:
        overlays.extend(p.get("overlay_lines") or [])
    return {
        "symbol": symbol.upper(),
        "total": len(exact),
        "patterns": exact,
        "overlay_lines": overlays[:20],
    }


@router.websocket("/ws/scanner")
async def ws_scanner(websocket: WebSocket) -> None:
    """Stream real-time M02 scanner events to connected dashboard clients."""
    await websocket.accept()
    services: ServiceContainer = websocket.app.state.services
    sub_id, queue = services.scanner.register_subscriber()
    try:
        await websocket.send_json(
            {
                "type": "scanner_connected",
                "overview": services.scanner.get_overview().model_dump(mode="json"),
            }
        )
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=5.0)
                await websocket.send_json(event)
            except TimeoutError:
                await websocket.send_json({"type": "heartbeat"})
    except WebSocketDisconnect:
        pass
    finally:
        services.scanner.unregister_subscriber(sub_id)
