"""M12 Strategy Library, M13 Regime Selector, M14 Weighted Voting & TradeIntent APIs."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.core.container import ServiceContainer, get_services
from app.strategies.models import StrategyCategory, StrategyConfigUpdate
from app.strategies.selector import REGIME_CATEGORY_ROUTING

router = APIRouter()
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


class SymbolTimeframeRequest(BaseModel):
    symbol: str
    timeframe: str = "M15"


class MultiMarketEvaluateRequest(BaseModel):
    market_scope: str = "ALL_MARKETS"  # ALL_MARKETS | ALL_FOREX | ALL_CRYPTO | MT5_BROKER | INDIVIDUAL
    symbols: list[str] | None = None
    timeframe: str = "M15"
    limit: int = 12


@router.post("/api/v1/strategies/evaluate-multi", tags=["Strategy Engine (M12-M14)"])
async def evaluate_multi_market_strategies(
    payload: MultiMarketEvaluateRequest, services: ServicesDep
) -> dict[str, Any]:
    """Evaluate M13/M14 regime selection & weighted voting independently per symbol."""
    scope = payload.market_scope.upper()
    target_syms: list[str] = []
    if payload.symbols:
        target_syms = [s.strip().upper() for s in payload.symbols if s.strip()]
    else:
        _, snaps = services.scanner.query_snapshots(limit=350)
        for sn in snaps:
            if not getattr(sn, "is_tradable", True):
                continue
            cat = getattr(getattr(sn, "category", None), "value", str(getattr(sn, "category", "")))
            if scope == "ALL_FOREX" and cat != "FOREX":
                continue
            if scope == "ALL_CRYPTO" and cat != "CRYPTO":
                continue
            if sn.broker_symbol not in target_syms:
                target_syms.append(sn.broker_symbol)
            if len(target_syms) >= payload.limit:
                break

    results: list[dict[str, Any]] = []
    for sym in target_syms[: payload.limit]:
        try:
            candles = services.chart_ta.get_candles(sym, payload.timeframe, count=120)
            if len(candles) < 30:
                continue
            vote, intent = await services.strategies.evaluate_voting(
                sym, timeframe=payload.timeframe, candles=candles
            )
            results.append(
                {
                    "symbol": sym,
                    "timeframe": payload.timeframe,
                    "direction": getattr(getattr(intent, "direction", None), "value", str(getattr(intent, "direction", "WAIT"))),
                    "confidence": round(float(getattr(intent, "confidence", 0.0) or 0.0), 3),
                    "buy_score": round(float(getattr(vote, "buy_score", 0.0) or 0.0), 3),
                    "sell_score": round(float(getattr(vote, "sell_score", 0.0) or 0.0), 3),
                    "eligible_strategy_count": getattr(vote, "eligible_strategy_count", 0),
                    "contributing_strategies": getattr(vote, "contributing_strategies", [])[:5],
                    "validation_status": getattr(intent, "validation_status", "UNTESTED"),
                }
            )
        except Exception:
            continue

    results.sort(key=lambda r: r["confidence"], reverse=True)
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    buys = sum(1 for r in results if r["direction"] == "BUY")
    sells = sum(1 for r in results if r["direction"] == "SELL")
    top = results[0] if results else None
    if top is not None:
        is_cal = top.get("validation_status") not in ("UNTESTED", "UNCALIBRATED", "INSUFFICIENT_DATA", None) and top["confidence"] > 0
        prob_hi = (
            f"Calibrated probability {top['confidence']*100:.1f}% hai."
            if is_cal
            else "Is candidate ki calibrated win probability verified nahi hai, isliye ise 80 percent qualified opportunity nahi maana ja sakta."
        )
        prob_en = (
            f"Calibrated probability {top['confidence']*100:.1f}%."
            if is_cal
            else "Calibrated win probability is unverified, so it does not qualify for the 80% gate."
        )
        top_str = f"Top preliminary signal {top['symbol']} {top['direction']}."
        speak_hi = f"Multi-market strategy evaluation complete ho gayi hai. Total {len(results)} symbols evaluate hue. {buys} BUY candidates, {sells} SELL candidates mile. Top preliminary signal {top['symbol']} {top['direction']} hai. {prob_hi}"
        speak_en = f"Multi-market strategy evaluation complete. {len(results)} symbols evaluated: {buys} BUY, {sells} SELL. {top_str} {prob_en}"
        summary = f"Evaluated {len(results)} symbols on {payload.timeframe}: {buys} BUY, {sells} SELL. {top_str} {prob_en}"
    else:
        summary = f"Evaluated {len(results)} symbols on {payload.timeframe}: no directional consensus."
        speak_hi = f"Multi-market strategy evaluation complete ho gayi hai. {len(results)} symbols check hue, koi clear directional signal nahi mila."
        speak_en = summary
    record_task_event(
        task_id=f"strat-multi-{uuid4().hex[:6]}",
        task_type="STRATEGY_VOTE",
        source_module="M12-M14",
        action_name=f"Multi-Market Strategy Evaluation ({scope})",
        symbol=top["symbol"] if top else None,
        timeframe=payload.timeframe,
        stage="COMPLETED",
        status="COMPLETED",
        result_summary=summary,
        speak_text=speak_hi,
        speak_text_en=speak_en,
        priority=SpeechPriority.NORMAL,
        cooldown_sec=2.0,
    )
    return {
        "market_scope": scope,
        "timeframe": payload.timeframe,
        "symbols_evaluated": len(results),
        "results": results,
    }


@router.get("/api/v1/strategies", tags=["Strategy Library (M12)"])
async def list_strategies(
    services: ServicesDep,
    category: StrategyCategory | None = None,
    enabled_only: bool = False,
    search: str | None = None,
    limit: int = Query(default=250, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    items = services.strategies.registry.list_all(
        category=category, enabled_only=enabled_only, search=search
    )
    total = len(items)
    page = items[offset : offset + limit]
    return {"total": total, "strategies": [m.model_dump(mode="json") for m in page]}


@router.get("/api/v1/strategies/categories", tags=["Strategy Library (M12)"])
async def list_strategy_categories(services: ServicesDep) -> dict[str, Any]:
    ov = services.strategies.registry.overview()
    return {
        "categories": [
            {"category": c.value, "count": ov["category_counts"].get(c.value, 0)}
            for c in StrategyCategory
        ]
    }


@router.get("/api/v1/strategies/overview", tags=["Strategy Library (M12)"])
async def strategies_overview(services: ServicesDep) -> dict[str, Any]:
    ov = services.strategies.registry.overview()
    ov["latest_voting_count"] = len(services.strategies.voting_history)
    ov["trade_intents_count"] = len(services.strategies.trade_intents)
    return ov


@router.get("/api/v1/strategies/leaderboard", tags=["Strategy Library (M12)"])
async def strategies_leaderboard(
    services: ServicesDep,
    category: StrategyCategory | None = None,
) -> dict[str, Any]:
    rows = services.strategies.registry.leaderboard(category=category)
    return {"count": len(rows), "leaderboard": rows}


@router.get("/api/v1/strategies/comparison", tags=["Strategy Library (M12)"])
async def compare_strategies(
    services: ServicesDep,
    ids: str = Query(default="TF_01,SMC_01,MR_01"),
) -> dict[str, Any]:
    id_list = [x.strip() for x in ids.split(",") if x.strip()]
    compared = []
    for sid in id_list:
        s = services.strategies.registry.get(sid)
        if s:
            compared.append(s.metadata.model_dump(mode="json"))
    return {"count": len(compared), "strategies": compared}


@router.get("/api/v1/strategies/signals", tags=["Strategy Library (M12)"])
async def strategy_signals(
    services: ServicesDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    sigs = list(reversed(services.strategies.signal_history[-limit:]))
    return {"count": len(sigs), "signals": [s.model_dump(mode="json") for s in sigs]}


@router.post("/api/v1/strategies/validate-all", tags=["Strategy Validation Gate"])
async def validate_all_strategies(
    services: ServicesDep,
    symbol: str = Query(default="EURUSD"),
    timeframe: str = Query(default="M15"),
) -> dict[str, Any]:
    gate = getattr(services, "strategy_validation_gate", None)
    if gate is None:
        raise HTTPException(status_code=503, detail="StrategyValidationGate not initialized")
    return gate.evaluate_all_strategies(
        services, symbol=symbol.upper(), timeframe=timeframe.upper()
    )


@router.get("/api/v1/strategies/validation-gate", tags=["Strategy Validation Gate"])
async def get_validation_gate_status(services: ServicesDep) -> dict[str, Any]:
    gate = getattr(services, "strategy_validation_gate", None)
    if gate is None:
        raise HTTPException(status_code=503, detail="StrategyValidationGate not initialized")
    recs = gate.list_records()
    return {
        "total": len(recs),
        "validated_count": len(gate.validated_strategy_ids()),
        "strategies": recs,
    }


@router.get("/api/v1/strategies/{strategy_id}", tags=["Strategy Library (M12)"])
async def get_strategy_detail(strategy_id: str, services: ServicesDep) -> dict[str, Any]:
    strat = services.strategies.registry.get(strategy_id)
    if not strat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategy not found.")
    return {"strategy": strat.metadata.model_dump(mode="json")}


@router.get("/api/v1/strategies/{strategy_id}/metrics", tags=["Strategy Library (M12)"])
async def get_strategy_metrics(strategy_id: str, services: ServicesDep) -> dict[str, Any]:
    strat = services.strategies.registry.get(strategy_id)
    if not strat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategy not found.")
    return {
        "strategy_id": strategy_id,
        "validation_status": strat.metadata.validation_status.value,
        "backtest_status": strat.metadata.backtest_status,
        "metrics": strat.metadata.metrics,
    }


@router.get("/api/v1/strategies/{strategy_id}/configuration", tags=["Strategy Library (M12)"])
async def get_strategy_config(strategy_id: str, services: ServicesDep) -> dict[str, Any]:
    strat = services.strategies.registry.get(strategy_id)
    if not strat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategy not found.")
    m = strat.metadata
    return {
        "strategy_id": m.strategy_id,
        "enabled": m.enabled,
        "parameters": m.parameters,
        "default_parameters": m.default_parameters,
        "supported_symbols": m.supported_symbols,
        "supported_timeframes": m.supported_timeframes,
        "supported_market_regimes": m.supported_market_regimes,
        "config_version": m.config_version,
    }


@router.put("/api/v1/strategies/{strategy_id}/configuration", tags=["Strategy Library (M12)"])
async def update_strategy_config(
    strategy_id: str,
    payload: StrategyConfigUpdate,
    services: ServicesDep,
) -> dict[str, Any]:
    try:
        updated = services.strategies.registry.update_configuration(strategy_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategy not found.")
    return {"strategy": updated.model_dump(mode="json")}


@router.post("/api/v1/strategies/{strategy_id}/enable", tags=["Strategy Library (M12)"])
async def enable_strategy(strategy_id: str, services: ServicesDep) -> dict[str, Any]:
    updated = services.strategies.registry.set_enabled(strategy_id, True)
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategy not found.")
    return {"strategy": updated.model_dump(mode="json")}


@router.post("/api/v1/strategies/{strategy_id}/disable", tags=["Strategy Library (M12)"])
async def disable_strategy(strategy_id: str, services: ServicesDep) -> dict[str, Any]:
    updated = services.strategies.registry.set_enabled(strategy_id, False)
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategy not found.")
    return {"strategy": updated.model_dump(mode="json")}


# --- M13 Market-Regime Selector ---


@router.get("/api/v1/selector/regime/{symbol}", tags=["Strategy Selector (M13)"])
async def selector_regime(
    symbol: str,
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
) -> dict[str, Any]:
    rep = await services.strategies.evaluate_selector(symbol, timeframe=timeframe)
    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "current_regime": rep.current_regime,
        "regime_probability": rep.regime_probability,
        "compatible_categories": [c.value for c in rep.compatible_categories],
        "routing_table": {k: [c.value for c in v] for k, v in REGIME_CATEGORY_ROUTING.items()},
    }


@router.get("/api/v1/selector/eligible/{symbol}", tags=["Strategy Selector (M13)"])
async def selector_eligible(
    symbol: str,
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
) -> dict[str, Any]:
    rep = await services.strategies.evaluate_selector(symbol, timeframe=timeframe)
    return {"selector_report": rep.model_dump(mode="json")}


@router.post("/api/v1/selector/evaluate", tags=["Strategy Selector (M13)"])
async def selector_evaluate(
    payload: SymbolTimeframeRequest,
    services: ServicesDep,
) -> dict[str, Any]:
    rep = await services.strategies.evaluate_selector(payload.symbol, timeframe=payload.timeframe)
    return {"selector_report": rep.model_dump(mode="json")}


# --- M14 Weighted Voting & TradeIntent ---


@router.get("/api/v1/voting/latest/{symbol}", tags=["Weighted Voting (M14)"])
async def voting_latest(symbol: str, services: ServicesDep) -> dict[str, Any]:
    res = services.strategies.latest_voting.get(symbol)
    if not res:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No voting result evaluated yet for {symbol}.",
        )
    return {"voting_result": res.model_dump(mode="json")}


@router.post("/api/v1/voting/evaluate", tags=["Weighted Voting (M14)"])
async def voting_evaluate(
    payload: SymbolTimeframeRequest,
    services: ServicesDep,
) -> dict[str, Any]:
    c_list = services.ai_engine._get_candles(payload.symbol, timeframe=payload.timeframe)
    if len(c_list) < 30:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Insufficient OHLCV candles ({len(c_list)} < 30) for {payload.symbol}.",
        )
    vote_res, intent = await services.strategies.evaluate_voting(
        payload.symbol, timeframe=payload.timeframe, candles=c_list
    )
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    dir_v = getattr(getattr(intent, "direction", None), "value", str(getattr(intent, "direction", "WAIT")))
    conf_pct = round(float(getattr(intent, "confidence", 0.0) or 0.0) * 100.0, 1)
    elig_cnt = getattr(vote_res, "eligible_strategy_count", 0)
    summary = f"{payload.symbol} {payload.timeframe} voting: {dir_v} ({conf_pct}% confidence, {elig_cnt} eligible strategies)."
    record_task_event(
        task_id=f"vote-{payload.symbol}-{uuid4().hex[:6]}",
        task_type="STRATEGY_VOTE",
        source_module="M14",
        action_name=f"Weighted Voting {payload.symbol} {payload.timeframe}",
        symbol=payload.symbol,
        timeframe=payload.timeframe,
        stage="COMPLETED",
        status="COMPLETED",
        result_summary=summary,
        speak_text=f"{payload.symbol} {payload.timeframe} weighted voting complete. {elig_cnt} strategies mein consensus {dir_v} hai with {conf_pct}% confidence.",
        speak_text_en=summary,
        priority=SpeechPriority.NORMAL,
        cooldown_sec=3.0,
    )
    return {
        "voting_result": vote_res.model_dump(mode="json"),
        "trade_intent": intent.model_dump(mode="json"),
    }


@router.get("/api/v1/voting/history", tags=["Weighted Voting (M14)"])
async def voting_history(
    services: ServicesDep,
    limit: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    hist = list(reversed(services.strategies.voting_history[-limit:]))
    return {"count": len(hist), "history": [v.model_dump(mode="json") for v in hist]}


@router.get("/api/v1/trade-intents", tags=["TradeIntent (M14)"])
async def list_trade_intents(services: ServicesDep) -> dict[str, Any]:
    items = list(reversed(list(services.strategies.trade_intents.values())))
    return {"count": len(items), "trade_intents": [i.model_dump(mode="json") for i in items]}


@router.get("/api/v1/trade-intents/{intent_id}", tags=["TradeIntent (M14)"])
async def get_trade_intent(intent_id: str, services: ServicesDep) -> dict[str, Any]:
    intent = services.strategies.trade_intents.get(intent_id)
    if not intent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="TradeIntent not found.")
    return {"trade_intent": intent.model_dump(mode="json")}


@router.get("/api/v1/macro/fred/series/{series_id}", tags=["Economic Calendar"])
async def fred_series_observations(series_id: str, services: ServicesDep) -> dict[str, Any]:
    return await services.news_macro.calendar.fetch_fred_series(series_id=series_id)
