"""M03 + M04 Chart Intelligence & Technical Analysis REST API Endpoints."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.core.container import ServiceContainer, get_services
from app.intelligence.chart_ta.indicators import INDICATOR_CATALOG
from app.intelligence.chart_ta.models import ChartType
from app.market_data.models import SUPPORTED_TIMEFRAMES, NormalizedCandle

router = APIRouter()
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


class CalculateRequest(BaseModel):
    timeframe: str = "M15"
    count: int = 200
    provider: str | None = None
    market: str | None = None
    indicators: list[str] | None = None
    candles: list[NormalizedCandle] | None = None


class SnapshotRequest(BaseModel):
    timeframe: str = "M15"
    count: int = 120
    provider: str | None = None
    market: str | None = None
    chart_type: ChartType = ChartType.CANDLESTICK
    candles: list[NormalizedCandle] | None = None


def _resolve_candles(
    services: ServiceContainer,
    symbol: str,
    timeframe: str,
    count: int,
) -> list[NormalizedCandle]:
    tf_key = timeframe.upper()
    if tf_key not in SUPPORTED_TIMEFRAMES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported timeframe '{timeframe}'.",
        )
    return services.chart_ta.get_candles(symbol, tf_key, count=count)


async def _resolve_candles_with_meta(
    services: ServiceContainer,
    symbol: str,
    timeframe: str,
    count: int,
    *,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    from app.market_data.provider_resolver import ProviderDataError, resolve_candles_async

    try:
        return await resolve_candles_async(
            services,
            symbol,
            timeframe,
            count=count,
            provider=provider,
            market=market,
        )
    except ProviderDataError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc


def _prov_meta(res: dict[str, Any]) -> dict[str, Any]:
    return {
        "symbol": res["symbol"],
        "original_symbol": res["original_symbol"],
        "timeframe": res["timeframe"],
        "provider": res["provider"],
        "provider_label": res["provider_label"],
        "market": res["market"],
        "volume_type": res["volume_type"],
        "data_state": res["data_state"],
        "latest_timestamp_utc": res["latest_timestamp_utc"],
        "freshness_seconds": res["freshness_seconds"],
        "execution_eligible": res["execution_eligible"],
        "valid_count": res["valid_count"],
        "gaps": res["gaps"],
        "error": res["error"],
    }


@router.get("/api/v1/analysis/chart-types", tags=["Analysis"])
async def list_chart_types(services: ServicesDep) -> dict[str, Any]:
    """Return all 12 supported chart types."""
    types = services.chart_ta.list_chart_types()
    return {"count": len(types), "chart_types": types}


@router.get("/api/v1/analysis/indicators-catalog", tags=["Analysis"])
async def list_indicator_catalog() -> dict[str, Any]:
    """Return the 42+ technical indicator inventory."""
    return {"count": len(INDICATOR_CATALOG), "indicators": INDICATOR_CATALOG}


@router.get("/api/v1/analysis/overview/{symbol}", tags=["Analysis"])
async def analysis_overview(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=200, ge=20, le=2000),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Return Chart Understanding report + confluence summary for a symbol."""
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    tf = timeframe.upper()
    res = await _resolve_candles_with_meta(services, symbol, timeframe, count, provider=provider, market=market)
    candles = res["candles"]
    report = services.chart_ta.understand_chart(res["symbol"], tf, candles)
    bias = str(getattr(report, "overall_bias", None) or getattr(report, "trend_bias", None) or "NEUTRAL")
    summary = f"{res['symbol']} {tf} ({res['provider']}) chart analysis complete ({len(candles)} candles), bias {bias}."
    record_task_event(
        task_id=f"chart-ov-{res['symbol']}-{tf}-{uuid4().hex[:6]}",
        task_type="CHART_ANALYSIS",
        source_module="M03/M04",
        action_name=f"Chart Analysis {res['symbol']} {tf}",
        symbol=res["symbol"],
        timeframe=tf,
        stage="COMPLETED",
        status="COMPLETED",
        result_summary=summary,
        speak_text=f"{res['symbol']} {tf} chart analysis complete ho gaya hai. {len(candles)} candles evaluate hui aur overall bias {bias} hai.",
        speak_text_en=summary,
        priority=SpeechPriority.NORMAL,
        cooldown_sec=8.0,
    )
    return {**_prov_meta(res), "overview": report.model_dump(mode="json")}


@router.get("/api/v1/analysis/indicators/{symbol}", tags=["Analysis"])
async def get_indicators(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=200, ge=1, le=2000),
    names: str | None = None,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Compute requested indicators and confluence for a symbol."""
    res = await _resolve_candles_with_meta(services, symbol, timeframe, count, provider=provider, market=market)
    selected = [x.strip().upper() for x in names.split(",") if x.strip()] if names else None
    computed = services.chart_ta.compute_indicators(res["candles"], selected)
    return {**_prov_meta(res), **computed}


@router.get("/api/v1/analysis/indicators/{symbol}/{timeframe}", tags=["Analysis"])
async def get_indicators_by_tf(
    symbol: str,
    timeframe: str,
    services: ServicesDep,
    count: int = Query(default=200, ge=1, le=2000),
    names: str | None = None,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Compute indicators for an explicit symbol + timeframe path."""
    return await get_indicators(symbol, services, timeframe=timeframe, count=count, names=names, provider=provider, market=market)


@router.get("/api/v1/analysis/candlestick-patterns/{symbol}", tags=["Analysis"])
async def get_candlestick_patterns(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=200, ge=1, le=2000),
    sensitivity: float = Query(default=0.1, ge=0.01, le=0.5),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Detect all 21 candlestick patterns on closed bars."""
    res = await _resolve_candles_with_meta(services, symbol, timeframe, count, provider=provider, market=market)
    patterns = services.chart_ta.candlesticks.detect_all(res["candles"], sensitivity=sensitivity)
    return {
        **_prov_meta(res),
        "count": len(patterns),
        "patterns": [p.model_dump(mode="json") for p in patterns],
    }


@router.get("/api/v1/analysis/chart-patterns/{symbol}", tags=["Analysis"])
async def get_chart_formations(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=250, ge=20, le=2000),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Detect all 14 chart formations using confirmed swings."""
    res = await _resolve_candles_with_meta(services, symbol, timeframe, count, provider=provider, market=market)
    formations = services.chart_ta.formations.detect_all(res["candles"])
    return {
        **_prov_meta(res),
        "count": len(formations),
        "formations": [f.model_dump(mode="json") for f in formations],
    }


@router.get("/api/v1/analysis/support-resistance/{symbol}", tags=["Analysis"])
async def get_support_resistance(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=250, ge=20, le=2000),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Detect clustered support and resistance zones."""
    res = await _resolve_candles_with_meta(services, symbol, timeframe, count, provider=provider, market=market)
    sup, res_z = services.chart_ta.sr.detect_zones(res["candles"])
    return {
        **_prov_meta(res),
        "support": [s.model_dump(mode="json") for s in sup],
        "resistance": [r.model_dump(mode="json") for r in res_z],
    }


@router.get("/api/v1/analysis/fibonacci/{symbol}", tags=["Analysis"])
async def get_fibonacci(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=200, ge=10, le=2000),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Compute swing-based Fibonacci Retracement and Extension levels."""
    res = await _resolve_candles_with_meta(services, symbol, timeframe, count, provider=provider, market=market)
    fib = services.chart_ta.fibonacci.calculate(res["candles"])
    return {
        **_prov_meta(res),
        "fibonacci": fib.model_dump(mode="json") if fib else None,
    }


@router.get("/api/v1/analysis/multi-timeframe/{symbol}", tags=["Analysis"])
async def get_multi_timeframe(
    symbol: str,
    services: ServicesDep,
    timeframes: str = "D1,H4,H1,M15",
    count: int = Query(default=150, ge=30, le=1000),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Evaluate multi-timeframe trend and momentum confluence using authoritative provider."""
    from app.intelligence.chart_ta.indicators import evaluate_confluence
    from app.intelligence.chart_ta.models import TrendDirection

    tfs = [t.strip().upper() for t in timeframes.split(",") if t.strip()]
    per_tf: list[dict[str, Any]] = []
    bull_tfs = 0
    bear_tfs = 0
    missing_tfs: list[str] = []
    last_meta: dict[str, Any] = {}

    for tf in tfs:
        try:
            res = await _resolve_candles_with_meta(services, symbol, tf, count, provider=provider, market=market)
            last_meta = _prov_meta(res)
            candles = res["candles"]
        except HTTPException as exc:
            missing_tfs.append(tf)
            per_tf.append({"timeframe": tf, "available": False, "bars": 0, "trend": "UNAVAILABLE", "reason": str(exc.detail)})
            continue

        if len(candles) < 30:
            missing_tfs.append(tf)
            per_tf.append(
                {
                    "timeframe": tf,
                    "available": False,
                    "bars": len(candles),
                    "provider": res["provider"],
                    "data_state": res["data_state"],
                    "trend": "UNAVAILABLE",
                    "reason": res["error"] or "Insufficient historical candles (< 30 bars).",
                }
            )
            continue

        conf = evaluate_confluence(candles, services.chart_ta.indicators)
        rsi = services.chart_ta.indicators.calculate(candles, "RSI")
        patterns = services.chart_ta.candlesticks.detect_all(candles[-10:])
        if conf.overall_direction == TrendDirection.BULLISH:
            bull_tfs += 1
        elif conf.overall_direction == TrendDirection.BEARISH:
            bear_tfs += 1
        per_tf.append(
            {
                "timeframe": tf,
                "available": True,
                "bars": len(candles),
                "provider": res["provider"],
                "data_state": res["data_state"],
                "latest_timestamp_utc": res["latest_timestamp_utc"],
                "trend": conf.overall_direction.value,
                "confluence_score": conf.confluence_score,
                "rsi": rsi.latest_value,
                "recent_patterns": [p.pattern_name for p in patterns[-3:]],
            }
        )

    agreement = (
        TrendDirection.BULLISH.value
        if bull_tfs > bear_tfs
        else TrendDirection.BEARISH.value
        if bear_tfs > bull_tfs
        else TrendDirection.NEUTRAL.value
    )
    return {
        "symbol": last_meta.get("symbol", symbol),
        "provider": last_meta.get("provider", provider or "unresolved"),
        "market": last_meta.get("market", market or "UNKNOWN"),
        "timeframes_evaluated": tfs,
        "missing_timeframes": missing_tfs,
        "overall_agreement": agreement,
        "conflicting_timeframes": bull_tfs > 0 and bear_tfs > 0,
        "breakdown": per_tf,
    }


@router.get("/api/v1/analysis/chart-data/{symbol}", tags=["Analysis"])
async def get_chart_data(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    chart_type: ChartType = ChartType.CANDLESTICK,
    count: int = Query(default=200, ge=1, le=2000),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Return standard or alternative transformed chart bars strictly from resolved provider."""
    res = await _resolve_candles_with_meta(services, symbol, timeframe, count, provider=provider, market=market)
    built = services.chart_ta.build_chart_data(res["candles"], chart_type=chart_type)
    return {**_prov_meta(res), **built}


@router.get("/api/v1/analysis/annotations/{symbol}", tags=["Analysis"])
async def get_annotations(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=200, ge=20, le=2000),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Return chart annotations (S/R, patterns, formations)."""
    res = await _resolve_candles_with_meta(services, symbol, timeframe, count, provider=provider, market=market)
    anns = services.chart_ta.build_annotations(res["symbol"], timeframe.upper(), res["candles"])
    return {**_prov_meta(res), "count": len(anns), "annotations": [a.model_dump(mode="json") for a in anns]}


@router.get("/api/v1/analysis/feature-dictionary/{symbol}", tags=["Analysis"])
async def get_feature_dictionary(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=200, ge=1, le=2000),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    """Return versioned FeatureDictionary for M11 and M12."""
    res = await _resolve_candles_with_meta(services, symbol, timeframe, count, provider=provider, market=market)
    fd = services.chart_ta.build_feature_dictionary(res["symbol"], timeframe.upper(), res["candles"])
    return {**_prov_meta(res), "feature_dictionary": fd.model_dump(mode="json")}


@router.post("/api/v1/analysis/calculate/{symbol}", tags=["Analysis"])
async def post_calculate(
    symbol: str,
    payload: CalculateRequest,
    services: ServicesDep,
) -> dict[str, Any]:
    """Calculate indicators and FeatureDictionary from resolved provider or supplied candles."""
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    tf = payload.timeframe.upper()
    task_id = f"ta-{symbol}-{tf}-{uuid4().hex[:6]}"
    meta: dict[str, Any] = {}
    if payload.candles is not None:
        candles = payload.candles
    else:
        res = await _resolve_candles_with_meta(
            services, symbol, payload.timeframe, payload.count, provider=payload.provider, market=payload.market
        )
        candles = res["candles"]
        meta = _prov_meta(res)
    ind = services.chart_ta.compute_indicators(candles, payload.indicators)
    fd = services.chart_ta.build_feature_dictionary(symbol, tf, candles)
    conf = ind.get("confluence", {}) if isinstance(ind, dict) else {}
    bias = str(conf.get("overall_bias") or getattr(fd, "trend_bias", None) or "NEUTRAL")
    ind_cnt = len(ind.get("indicators", {})) if isinstance(ind, dict) else 0
    summary = f"{symbol} {tf} TA complete: {ind_cnt} indicators, bias {bias}."
    record_task_event(
        task_id=task_id,
        task_type="CHART_ANALYSIS",
        source_module="M03/M04",
        action_name=f"Chart TA {symbol} {tf}",
        symbol=symbol,
        timeframe=tf,
        stage="COMPLETED",
        status="COMPLETED",
        result_summary=summary,
        speak_text=f"{symbol} {tf} chart analysis complete hai. {ind_cnt} indicators evaluate hue aur overall bias {bias} hai.",
        speak_text_en=summary,
        priority=SpeechPriority.NORMAL,
        cooldown_sec=3.0,
    )
    return {
        **meta,
        "indicators": ind["indicators"],
        "confluence": ind["confluence"],
        "feature_dictionary": fd.model_dump(mode="json"),
    }


@router.post("/api/v1/analysis/snapshot/{symbol}", tags=["Analysis"])
async def post_snapshot(
    symbol: str,
    payload: SnapshotRequest,
    services: ServicesDep,
) -> dict[str, Any]:
    """Render an annotated PNG chart screenshot locally (and to Supabase if configured)."""
    meta_out: dict[str, Any] = {}
    if payload.candles is not None:
        candles = payload.candles
    else:
        res = await _resolve_candles_with_meta(
            services, symbol, payload.timeframe, payload.count, provider=payload.provider, market=payload.market
        )
        candles = res["candles"]
        meta_out = _prov_meta(res)
    if not candles:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No candles available for '{symbol}' to render snapshot.",
        )
    sup, res_z = services.chart_ta.sr.detect_zones(candles)
    cdl = [p.pattern_name for p in services.chart_ta.candlesticks.detect_all(candles[-20:])]
    meta = services.chart_ta.renderer.render_png(
        symbol=symbol,
        timeframe=payload.timeframe.upper(),
        candles=candles,
        chart_type=payload.chart_type.value,
        support_zones=sup,
        resistance_zones=res_z,
        detected_patterns=cdl,
    )
    return {**meta_out, "snapshot": meta}
