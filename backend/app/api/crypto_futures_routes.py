"""FastAPI REST API for the Crypto Futures Market Analysis & Signal Intelligence Engine."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.container import ServiceContainer, get_services
from app.crypto_futures.strategies import STRATEGY_REGISTRY

router = APIRouter(prefix="/api/v1/crypto-futures", tags=["Crypto Futures Intelligence"])


def _cf(services: ServiceContainer) -> Any:
    eng = getattr(services, "crypto_futures", None)
    if eng is None:
        raise HTTPException(status_code=503, detail="CryptoFuturesEngine not initialized")
    return eng


@router.get("/overview")
async def get_overview(services: ServiceContainer = Depends(get_services)) -> dict[str, Any]:
    return _cf(services).overview()


@router.get("/ws-status")
async def get_ws_status(services: ServiceContainer = Depends(get_services)) -> dict[str, Any]:
    return _cf(services).data.health()


@router.get("/universe")
async def get_universe(
    tier: str = Query("ALL"),
    search: str | None = Query(None),
    limit: int = Query(100, ge=1, le=600),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    eng = _cf(services)
    items = eng.data.list_universe(tier=tier, search=search, limit=limit)
    return {
        "provider": "binance_futures_public",
        "contract_type": "PERPETUAL",
        "quote_asset": "USDT",
        "total_eligible": len(eng.data.universe),
        "excluded_summary": eng.data.excluded_contracts_summary,
        "count": len(items),
        "items": [m.model_dump(mode="json") for m in items],
    }


@router.post("/universe/refresh")
async def refresh_universe(
    tier1_count: int = Query(15, ge=1, le=50),
    tier2_count: int = Query(40, ge=1, le=200),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    return await _cf(services).data.refresh_universe(tier1_count=tier1_count, tier2_count=tier2_count, start_ws=True)


@router.post("/scan")
async def trigger_scan(
    symbols: str | None = Query(None, description="Comma-separated USD-M USDT perpetual symbols"),
    max_symbols: int = Query(10, ge=1, le=40),
    timeframes: str = Query("M15,H1,H4,D1"),
    primary_tf: str = Query("M15"),
    refresh_universe: bool = Query(True),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    eng = _cf(services)
    sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()] if symbols else None
    tf_tuple = tuple(t.strip().upper() for t in timeframes.split(",") if t.strip())
    return await eng.run_scan_cycle(
        symbols=sym_list,
        max_symbols=max_symbols,
        timeframes=tf_tuple,
        primary_tf=primary_tf.upper(),
        refresh_universe=refresh_universe,
    )


@router.get("/cycles")
async def get_cycles(
    limit: int = Query(20, ge=1, le=100),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    rows = _cf(services).store.list_cycles(limit=limit)
    return {"count": len(rows), "cycles": rows}


@router.get("/symbols")
async def list_symbol_analyses(
    limit: int = Query(100, ge=1, le=500),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    rows = _cf(services).store.list_symbol_analyses(limit=limit)
    return {"count": len(rows), "items": rows}


@router.get("/symbols/{symbol}")
async def get_symbol_detail(
    symbol: str,
    live: bool = Query(False),
    timeframes: str = Query("M1,M5,M15,M30,H1,H4,D1,W1"),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    eng = _cf(services)
    sym = symbol.upper()
    if live:
        tfs = tuple(t.strip().upper() for t in timeframes.split(",") if t.strip())
        doc, _, _, _ = await eng.analyze_symbol(sym, timeframes=tfs, generate_signals=False)
        return doc
    doc = eng.store.get_symbol_analysis(sym)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"No persisted Crypto Futures analysis for {sym}; call with ?live=true or run /scan.")
    return doc


@router.get("/derivatives/{symbol}")
async def get_derivatives(
    symbol: str,
    period: str = Query("15m"),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    eng = _cf(services)
    sym = symbol.upper()
    raw = await eng.data.fetch_derivatives_raw(sym, period=period)
    c15 = await eng.data.fetch_candles(sym, "M15", limit=30, exclude_unclosed=True)
    snap = eng.derivatives.analyze(sym, raw, candles_15m=c15)
    return snap.model_dump(mode="json")


@router.get("/signals")
async def list_signals(
    symbol: str | None = Query(None),
    direction: str = Query("ALL"),
    state: str = Query("ALL"),
    strategy_id: str = Query("ALL"),
    limit: int = Query(100, ge=1, le=500),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    rows = _cf(services).store.list_signals(
        symbol=symbol, direction=direction, state=state, strategy_id=strategy_id, limit=limit
    )
    return {"count": len(rows), "signals": rows}


@router.get("/opportunity-view")
async def get_opportunity_view(
    include_history: bool = Query(True),
    limit_signals: int = Query(500, ge=10, le=1000),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    """Authoritative Crypto Futures sections A-F sharing GlobalOpportunityEngine qualification gates."""
    from app.opportunities.crypto_futures_adapter import build_crypto_futures_opportunity_view

    opp_eng = getattr(services, "opportunities", None)
    min_rr = float(opp_eng.min_rr) if opp_eng is not None else 1.3
    min_cal_p = (
        float(opp_eng.hunter_config.min_calibrated_win_probability)
        if (opp_eng is not None and getattr(opp_eng, "hunter_config", None) is not None)
        else 0.80
    )
    return build_crypto_futures_opportunity_view(
        services,
        limit_signals=limit_signals,
        min_rr=min_rr,
        min_calibrated_prob=min_cal_p,
        include_history=include_history,
    )


@router.get("/signals/{signal_id}/lifecycle")
async def get_signal_lifecycle(
    signal_id: str,
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    rec = _cf(services).store.get_signal(signal_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Signal {signal_id} not found")
    return rec.model_dump(mode="json")


@router.get("/performance")
async def get_performance(
    source_mode: str = Query("ALL", description="ALL | SHADOW | DEMO | PAPER | BACKTEST"),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    return _cf(services).store.performance_summary(source_mode=source_mode)


@router.get("/performance/ten-signal-view")
async def get_ten_signal_view(
    source_mode: str = Query("SHADOW", description="SHADOW | DEMO | PAPER | BACKTEST | ALL"),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    p = _cf(services).store.performance_summary(source_mode=source_mode)
    return {
        "source_mode_filter": p["source_mode_filter"],
        "ten_signal_view": p["ten_signal_view"],
        "calibration_status": p["calibration"]["status"],
    }


@router.get("/calibration")
async def get_probability_calibration(
    source_mode: str = Query("SHADOW"),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    p = _cf(services).store.performance_summary(source_mode=source_mode)
    return p["calibration"]


@router.get("/strategy-leaderboard")
async def get_strategy_leaderboard(
    source_mode: str = Query("ALL"),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    p = _cf(services).store.performance_summary(source_mode=source_mode)
    return {
        "count": len(p["strategy_leaderboard"]),
        "source_mode_filter": p["source_mode_filter"],
        "strategies": p["strategy_leaderboard"],
    }


@router.get("/fincept-research")
async def get_fincept_research(
    symbol: str = Query("BTCUSDT"),
    timeframe: str = Query("H1"),
    refresh: bool = Query(False),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    eng = _cf(services)
    sym = symbol.upper()
    tf = timeframe.upper()
    candles = eng.data.load_cached_candles_duckdb(sym, tf, limit=600)
    if len(candles) < 60:
        try:
            candles = await eng.data.fetch_candles(sym, tf, limit=300, exclude_unclosed=True)
        except Exception:
            candles = []
    cross_map: dict[str, list[Any]] = {}
    for csym in ("BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT"):
        cbars = eng.data.load_cached_candles_duckdb(csym, tf, limit=250)
        if len(cbars) >= 60:
            cross_map[csym] = cbars
    return await eng.fincept.snapshot(
        refresh=refresh,
        candles=candles or None,
        symbol=sym,
        timeframe=tf,
        cross_asset_candles=cross_map if len(cross_map) >= 2 else None,
    )


@router.get("/coverage")
async def get_coverage_status(services: ServiceContainer = Depends(get_services)) -> dict[str, Any]:
    eng = _cf(services)
    return eng.coverage.status(eng.data.universe, excluded_summary=eng.data.excluded_contracts_summary)


@router.get("/conflicts")
async def get_signal_conflicts(services: ServiceContainer = Depends(get_services)) -> dict[str, Any]:
    return _cf(services).conflict_summary()


@router.get("/research-jobs")
async def list_research_jobs(
    limit: int = Query(20, ge=1, le=100),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    rows = _cf(services).research_store.list_jobs(limit=limit)
    return {"count": len(rows), "jobs": rows}


@router.post("/research-jobs/validate")
async def launch_validation_job(
    symbols: str = Query("BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT,XRPUSDT"),
    timeframe: str = Query("H1"),
    candle_limit: int = Query(4500, ge=250, le=6000),
    strategy_version: str = Query("1.0.0", description="1.0.0 baseline | 2.0.0 R:R>=1.85 research"),
    strategies: str | None = Query(None),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    from app.crypto_futures.strategies import STRATEGY_V2_RESEARCH_PARAMS

    eng = _cf(services)
    sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    strat_list = [s.strip().upper() for s in strategies.split(",") if s.strip()] if strategies else None
    p_ov = STRATEGY_V2_RESEARCH_PARAMS if strategy_version == "2.0.0" else None
    return eng.start_validation_job(
        symbols=sym_list,
        timeframe=timeframe.upper(),
        candle_limit=candle_limit,
        strategies=strat_list,
        params_override_map=p_ov,
        strategy_version=strategy_version,
    )


@router.get("/validation-history")
async def list_validation_history(
    strategy_id: str | None = Query(None),
    symbol: str | None = Query(None),
    timeframe: str | None = Query(None),
    limit: int = Query(200, ge=1, le=500),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    rows = _cf(services).research_store.list_validation_history(
        strategy_id=strategy_id, symbol=symbol, timeframe=timeframe, limit=limit
    )
    return {"count": len(rows), "history": rows}


@router.get("/ablations")
async def list_feature_ablations(
    limit: int = Query(100, ge=1, le=300),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    rows = _cf(services).research_store.list_ablations(limit=limit)
    return {"count": len(rows), "ablations": rows}


@router.post("/ablations/run")
async def run_feature_ablations_endpoint(
    symbols: str = Query("BTCUSDT,ETHUSDT,SOLUSDT"),
    timeframe: str = Query("H1"),
    candle_limit: int = Query(4500, ge=250, le=6000),
    strategies: str | None = Query(None),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    eng = _cf(services)
    sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    strat_list = [s.strip().upper() for s in strategies.split(",") if s.strip()] if strategies else None
    rows = await eng.run_ablation_research(symbols=sym_list, strategies=strat_list, timeframe=timeframe.upper(), candle_limit=candle_limit)
    return {"count": len(rows), "ablations": rows}


@router.get("/reflexions")
async def get_loss_reflexions(
    q: str | None = Query(None),
    limit: int = Query(20, ge=1, le=200),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    rows = _cf(services).fincept.reflexions.query(q=q, limit=limit)
    return {"count": len(rows), "reflexions": rows}


@router.post("/history/archive")
async def archive_historical_data(
    symbols: str = Query("BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT,XRPUSDT"),
    timeframe: str = Query("H1"),
    bars: int = Query(4500, ge=250, le=6000),
    funding_records: int = Query(1000, ge=100, le=2000),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    eng = _cf(services)
    sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    out: list[dict[str, Any]] = []
    async with eng.data._new_client() as client:
        for sym in sym_list:
            try:
                cs = await eng.data.fetch_candles_paginated(sym, timeframe.upper(), total_bars=bars, client=client)
                fr = await eng.data.fetch_funding_history_paginated(sym, total_records=funding_records, client=client)
                oi = await eng.data.archive_oi_history(sym, period="1h", limit=500, client=client)
                out.append({
                    "symbol": sym,
                    "timeframe": timeframe.upper(),
                    "candles_archived": len(cs),
                    "period_start_utc": cs[0].timestamp_utc if cs else None,
                    "period_end_utc": cs[-1].timestamp_utc if cs else None,
                    "funding_archived": len(fr),
                    "oi_archived": oi["archived_rows"],
                    "oi_retention_note": oi["retention_note"],
                })
            except Exception as exc:
                out.append({"symbol": sym, "error": str(exc)[:180]})
    return {"count": len(out), "results": out}


@router.get("/strategies")
async def list_strategies() -> dict[str, Any]:
    return {"count": len(STRATEGY_REGISTRY), "strategies": [s.metadata() for s in STRATEGY_REGISTRY.values()]}


@router.get("/validations")
async def list_validations(
    symbol: str | None = Query(None),
    strategy_id: str | None = Query(None),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    rows = _cf(services).store.list_validations(symbol=symbol, strategy_id=strategy_id)
    return {"count": len(rows), "validations": rows}


@router.post("/backtest")
async def run_backtest(
    symbols: str = Query("BTCUSDT,ETHUSDT,SOLUSDT"),
    timeframe: str = Query("H1"),
    candle_limit: int = Query(1000, ge=250, le=6000),
    strategies: str | None = Query(None),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    eng = _cf(services)
    sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    strat_list = [s.strip().upper() for s in strategies.split(",") if s.strip()] if strategies else None
    results = await eng.run_backtest_validation(
        symbols=sym_list, timeframe=timeframe.upper(), candle_limit=candle_limit, strategies=strat_list
    )
    return {"count": len(results), "results": results}


@router.get("/readiness-gates")
async def get_readiness_gates(services: ServiceContainer = Depends(get_services)) -> dict[str, Any]:
    return _cf(services).readiness_gates()


@router.get("/demo-readiness")
async def get_demo_readiness(services: ServiceContainer = Depends(get_services)) -> dict[str, Any]:
    exch = getattr(services, "exchange_execution", None)
    fut = getattr(exch, "futures", None) if exch is not None else None
    eng = _cf(services)
    bt_rules = eng.data.universe.get("BTCUSDT")
    rg = eng.readiness_gates()
    return {
        "official_demo_base_url": "https://demo-fapi.binance.com",
        "legacy_testnet_base_url": "https://testnet.binancefuture.com",
        "live_base_url": "https://fapi.binance.com",
        "live_trading_enabled": False,
        "real_trading_authorized": False,
        "demo_verdict": rg["demo_verdict"],
        "demo_blockers": rg["demo_blockers"],
        "live_verdict": rg["verdict"],
        "adapter_configured": bool(fut and fut.credentials().configured),
        "adapter_environment": fut.credentials().environment.value if fut else "DISABLED",
        "adapter_capability": fut.capability().value if fut else "DATA_ONLY",
        "btc_symbol_filters_sample": bt_rules.model_dump(mode="json") if bt_rules else None,
        "note": "Configure Binance Futures Demo/Testnet API keys via /api/v1/exchange/binance-futures/credentials (DPAPI encrypted) to enable authenticated Demo order-lifecycle verification.",
    }


@router.get("/universe-screen")
async def get_universe_screen(
    limit: int = Query(600, ge=1, le=1000),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    """Stage A lightweight full-universe screen + market-wide breadth & relative strength."""
    from app.crypto_futures.market_intelligence import compute_market_breadth

    eng = _cf(services)
    rows = eng.coverage.get_universe_screen(limit=limit)
    breadth = compute_market_breadth(rows)
    return {
        "count": len(rows),
        "eligible_universe": len(eng.data.universe),
        "screen_coverage_pct": round(len(rows) / max(len(eng.data.universe), 1) * 100.0, 2) if eng.data.universe else 0.0,
        "breadth": breadth,
        "rows": rows,
    }


@router.get("/intelligence")
async def get_phase19_1_intelligence(
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    """Latest Phase 19.1 market breadth, 13-state regime snapshots, false-breakout & SMC stats."""
    import json as _json
    from app.crypto_futures.market_intelligence import compute_market_breadth

    eng = _cf(services)
    screen_rows = eng.coverage.get_universe_screen(limit=600)
    breadth = compute_market_breadth(screen_rows)
    p191: dict[str, Any] = {}
    try:
        conn = eng.store.sqlite._connect()
        try:
            row = conn.execute(
                "SELECT summary_json FROM cf_phase19_1_research ORDER BY created_at_utc DESC LIMIT 1"
            ).fetchone()
            if row:
                d = _json.loads(row["summary_json"])
                p191 = {
                    "run_id": d.get("run_id"),
                    "dataset_version": d.get("dataset_version"),
                    "regime_snapshots": d.get("regime_snapshots"),
                    "false_breakout_evaluations": d.get("false_breakout_evaluations"),
                    "smc_summaries": d.get("smc_summaries"),
                }
        finally:
            conn.close()
    except Exception:
        pass
    return {"breadth": breadth, "phase19_1": p191}


@router.get("/research-19-1")
async def get_phase19_1_research(
    include_all_configs: bool = Query(False),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    """Return latest persisted Phase 19.1 independent causal research report."""
    import json as _json

    eng = _cf(services)
    try:
        conn = eng.store.sqlite._connect()
        try:
            row = conn.execute(
                "SELECT summary_json FROM cf_phase19_1_research ORDER BY created_at_utc DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
    except Exception:
        row = None
    if not row:
        return {"available": False, "message": "No Phase 19.1 research run persisted yet."}
    d = _json.loads(row["summary_json"])
    if not include_all_configs:
        d.pop("all_configs", None)
    return {"available": True, **d}


@router.get("/research-19-2")
async def get_phase19_2_research(
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    """Return latest Phase 19.2 3-fold walk-forward, holdout audit & rolling SHADOW windows."""
    import json as _json

    eng = _cf(services)
    try:
        conn = eng.store.sqlite._connect()
        try:
            row = conn.execute(
                "SELECT summary_json FROM cf_phase19_2_research ORDER BY created_at_utc DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
    except Exception:
        row = None
    if not row:
        return {"available": False, "message": "No Phase 19.2 research run persisted yet."}
    return {"available": True, **_json.loads(row["summary_json"])}


@router.get("/learning-events")
async def get_learning_events(
    limit: int = Query(50, ge=1, le=200),
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    """Return controlled Champion/Challenger self-learning event ledger."""
    eng = _cf(services)
    try:
        conn = eng.store.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM cf_learning_events ORDER BY created_at_utc DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return {"count": len(rows), "events": [dict(r) for r in rows]}
        finally:
            conn.close()
    except Exception:
        return {"count": 0, "events": []}


@router.get("/research-20-1")
async def get_phase20_1_research(
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    """Return latest Phase 20.1 advanced quant research, 2x cost stress & cohort stats."""
    import json as _json

    eng = _cf(services)
    try:
        conn = eng.store.sqlite._connect()
        try:
            row = conn.execute(
                "SELECT summary_json FROM cf_phase20_1_research ORDER BY created_at_utc DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
    except Exception:
        row = None
    if not row:
        return {"available": False, "message": "No Phase 20.1 research run persisted yet."}
    return {"available": True, **_json.loads(row["summary_json"])}


@router.get("/ml-phase20-2")
async def get_phase20_2_ml(
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    """Return latest Phase 20.2 ML meta-labeling, calibration, River & ADWIN drift results."""
    import json as _json

    eng = _cf(services)
    try:
        conn = eng.store.sqlite._connect()
        try:
            row = conn.execute(
                "SELECT summary_json FROM cf_phase20_2_ml ORDER BY created_at_utc DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
    except Exception:
        row = None
    if not row:
        return {"available": False, "message": "No Phase 20.2 ML run persisted yet."}
    return {"available": True, **_json.loads(row["summary_json"])}


@router.get("/phase20-2-1")
async def get_phase20_2_1_research(
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    """Return latest Phase 20.2.1 leak-free River, 16F ML ensemble, alpha factors & tail risk."""
    import json as _json

    eng = _cf(services)
    try:
        conn = eng.store.sqlite._connect()
        try:
            row = conn.execute(
                "SELECT summary_json FROM cf_phase20_2_1_research ORDER BY created_at_utc DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
    except Exception:
        row = None
    if not row:
        return {"available": False, "message": "No Phase 20.2.1 research run persisted yet."}
    return {"available": True, **_json.loads(row["summary_json"])}


@router.get("/phase20-2-2")
async def get_phase20_2_2_research(
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    """Return latest Phase 20.2.2 Optuna LightGBM/HistGB, quartile ranking & calibration."""
    import json as _json

    eng = _cf(services)
    try:
        conn = eng.store.sqlite._connect()
        try:
            row = conn.execute(
                "SELECT summary_json FROM cf_phase20_2_2_research ORDER BY created_at_utc DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
    except Exception:
        row = None
    if not row:
        return {"available": False, "message": "No Phase 20.2.2 research run persisted yet."}
    return {"available": True, **_json.loads(row["summary_json"])}


@router.get("/phase20-2-3")
async def get_phase20_2_3_research(
    services: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    """Return latest Phase 20.2.3 signal reconciliation, strategy-specific ML & holdout ledger."""
    import json as _json

    eng = _cf(services)
    try:
        conn = eng.store.sqlite._connect()
        try:
            row = conn.execute(
                "SELECT summary_json FROM cf_phase20_2_3_research ORDER BY created_at_utc DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
    except Exception:
        row = None
    if not row:
        return {"available": False, "message": "No Phase 20.2.3 research run persisted yet."}
    return {"available": True, **_json.loads(row["summary_json"])}
