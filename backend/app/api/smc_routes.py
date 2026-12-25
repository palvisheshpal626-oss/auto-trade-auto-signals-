"""M05 Price Action & M06 SMC REST API Endpoints."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.core.container import ServiceContainer, get_services
from app.market_data.models import SUPPORTED_TIMEFRAMES, NormalizedCandle

router = APIRouter()
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


class SMCAnalyzeRequest(BaseModel):
    timeframe: str = "M15"
    count: int = 250
    provider: str | None = None
    market: str | None = None
    candles: list[NormalizedCandle] | None = None


def _validate_tf(timeframe: str) -> str:
    tf = timeframe.upper()
    if tf not in SUPPORTED_TIMEFRAMES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported timeframe '{timeframe}'.",
        )
    return tf


async def _resolve_smc(
    services: ServiceContainer,
    symbol: str,
    timeframe: str,
    count: int = 250,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    from app.market_data.provider_resolver import ProviderDataError, resolve_candles_async

    tf = _validate_tf(timeframe)
    try:
        resolved = await resolve_candles_async(
            services, symbol, tf, count=count, provider=provider, market=market
        )
    except ProviderDataError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc
    res = await services.smc.analyze(
        symbol=resolved["symbol"], timeframe=tf, candles=resolved["candles"], count=count
    )
    return {
        **res,
        "provider": resolved["provider"],
        "provider_label": resolved["provider_label"],
        "market": resolved["market"],
        "volume_type": resolved["volume_type"],
        "data_state": resolved["data_state"],
        "latest_timestamp_utc": resolved["latest_timestamp_utc"],
        "freshness_seconds": resolved["freshness_seconds"],
        "execution_eligible": resolved["execution_eligible"],
        "error": resolved["error"],
    }


@router.post("/api/v1/smc/analyze/{symbol}", tags=["SMC & Price Action"])
async def analyze_smc(
    symbol: str,
    payload: SMCAnalyzeRequest,
    services: ServicesDep,
) -> dict[str, Any]:
    """Run full M05 + M06 analysis from resolved provider or supplied closed candles."""
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    tf = _validate_tf(payload.timeframe)
    if payload.candles is not None:
        res = await services.smc.analyze(
            symbol=symbol,
            timeframe=tf,
            candles=payload.candles,
            count=payload.count,
        )
    else:
        res = await _resolve_smc(
            services, symbol, tf, count=payload.count, provider=payload.provider, market=payload.market
        )
    ob_cnt = len(res.get("order_blocks", []) or []) if isinstance(res, dict) else 0
    fvg_cnt = len(res.get("fvg", []) or []) if isinstance(res, dict) else 0
    bias = str(res.get("bias") or res.get("structure_bias") or "NEUTRAL") if isinstance(res, dict) else "NEUTRAL"
    summary = f"{symbol} {tf} SMC complete: {ob_cnt} order blocks, {fvg_cnt} FVG zones, bias {bias}."
    record_task_event(
        task_id=f"smc-{symbol}-{tf}-{uuid4().hex[:6]}",
        task_type="SMC_ANALYSIS",
        source_module="M05/M06",
        action_name=f"SMC & Price Action {symbol} {tf}",
        symbol=symbol,
        timeframe=tf,
        stage="COMPLETED",
        status="COMPLETED",
        result_summary=summary,
        speak_text=f"{symbol} {tf} Smart Money analysis complete. {ob_cnt} order blocks aur {fvg_cnt} FVG zones mile, structure bias {bias} hai.",
        speak_text_en=summary,
        priority=SpeechPriority.NORMAL,
        cooldown_sec=3.0,
    )
    return res


@router.get("/api/v1/price-action/structure/{symbol}", tags=["Price Action"])
async def get_price_action_structure(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=250, ge=20, le=2000),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {
        "symbol": res["symbol"],
        "provider": res["provider"],
        "market": res["market"],
        "timeframe": res["timeframe"],
        "external_trend": res["external_trend"],
        "internal_trend": res["internal_trend"],
        "bos": res["bos"],
        "choch": res["choch"],
        "mss": res["mss"],
    }


@router.get("/api/v1/price-action/swings/{symbol}", tags=["Price Action"])
async def get_price_action_swings(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=250, ge=20, le=2000),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {
        "symbol": res["symbol"],
        "provider": res["provider"],
        "market": res["market"],
        "timeframe": res["timeframe"],
        "external_swings": res["external_swings"],
        "internal_swings": res["internal_swings"],
    }


@router.get("/api/v1/smc/overview/{symbol}", tags=["SMC & Price Action"])
async def get_smc_overview(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = Query(default=250, ge=20, le=2000),
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    return await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)


@router.get("/api/v1/smc/bos/{symbol}", tags=["SMC & Price Action"])
async def get_smc_bos(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"symbol": res["symbol"], "provider": res["provider"], "timeframe": res["timeframe"], "bos": res["bos"]}


@router.get("/api/v1/smc/choch/{symbol}", tags=["SMC & Price Action"])
async def get_smc_choch(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"symbol": res["symbol"], "provider": res["provider"], "timeframe": res["timeframe"], "choch": res["choch"]}


@router.get("/api/v1/smc/mss/{symbol}", tags=["SMC & Price Action"])
async def get_smc_mss(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"symbol": res["symbol"], "provider": res["provider"], "timeframe": res["timeframe"], "mss": res["mss"]}


@router.get("/api/v1/smc/order-blocks/{symbol}", tags=["SMC & Price Action"])
async def get_smc_order_blocks(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    active_only: bool = False,
    count: int = 250,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    obs = res["order_blocks"]
    if active_only:
        obs = [z for z in obs if z["mitigation_state"] != "INVALIDATED"]
    return {"symbol": res["symbol"], "provider": res["provider"], "timeframe": res["timeframe"], "order_blocks": obs}


@router.get("/api/v1/smc/fvg/{symbol}", tags=["SMC & Price Action"])
async def get_smc_fvg(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    active_only: bool = False,
    count: int = 250,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    fvgs = res["fvg"]
    if active_only:
        fvgs = [z for z in fvgs if z["mitigation_state"] != "INVALIDATED"]
    return {"symbol": res["symbol"], "provider": res["provider"], "timeframe": res["timeframe"], "fvg": fvgs}


@router.get("/api/v1/smc/ifvg/{symbol}", tags=["SMC & Price Action"])
async def get_smc_ifvg(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"symbol": res["symbol"], "provider": res["provider"], "timeframe": res["timeframe"], "ifvg": res["ifvg"]}


@router.get("/api/v1/smc/liquidity/{symbol}", tags=["SMC & Price Action"])
async def get_smc_liquidity(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {
        "symbol": res["symbol"],
        "provider": res["provider"],
        "timeframe": res["timeframe"],
        "liquidity_pools": res["liquidity_pools"],
    }


@router.get("/api/v1/smc/sweeps/{symbol}", tags=["SMC & Price Action"])
async def get_smc_sweeps(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"symbol": res["symbol"], "provider": res["provider"], "timeframe": res["timeframe"], "sweeps": res["sweeps"]}


@router.get("/api/v1/smc/premium-discount/{symbol}", tags=["SMC & Price Action"])
async def get_smc_premium_discount(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {
        "symbol": res["symbol"],
        "provider": res["provider"],
        "timeframe": res["timeframe"],
        "premium_discount": res["premium_discount"],
    }


@router.get("/api/v1/smc/breaker-blocks/{symbol}", tags=["SMC & Price Action"])
async def get_smc_breaker_blocks(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {
        "symbol": res["symbol"],
        "provider": res["provider"],
        "timeframe": res["timeframe"],
        "breaker_blocks": res["breaker_blocks"],
    }


@router.get("/api/v1/smc/mitigation-blocks/{symbol}", tags=["SMC & Price Action"])
async def get_smc_mitigation_blocks(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {
        "symbol": res["symbol"],
        "provider": res["provider"],
        "timeframe": res["timeframe"],
        "mitigation_blocks": res["mitigation_blocks"],
    }


@router.get("/api/v1/smc/inducement/{symbol}", tags=["SMC & Price Action"])
async def get_smc_inducement(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"symbol": res["symbol"], "provider": res["provider"], "timeframe": res["timeframe"], "inducement": res["inducement"]}


@router.get("/api/v1/smc/displacement/{symbol}", tags=["SMC & Price Action"])
async def get_smc_displacement(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"symbol": res["symbol"], "provider": res["provider"], "timeframe": res["timeframe"], "displacement": res["displacement"]}


@router.get("/api/v1/smc/session-ranges/{symbol}", tags=["SMC & Price Action"])
async def get_smc_session_ranges(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 250, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {
        "symbol": res["symbol"],
        "provider": res["provider"],
        "timeframe": res["timeframe"],
        "session_ranges": res["session_ranges"],
    }


@router.get("/api/v1/smc/multi-timeframe/{symbol}", tags=["SMC & Price Action"])
async def get_smc_multi_timeframe(
    symbol: str,
    services: ServicesDep,
    timeframes: str = "D1,H4,H1,M15",
    count: int = 200,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    from datetime import UTC, datetime

    tfs = [_validate_tf(t.strip()) for t in timeframes.split(",") if t.strip()]
    breakdown: list[dict[str, Any]] = []
    bull_count = 0
    bear_count = 0
    resolved_prov = provider or "unresolved"
    resolved_mkt = market or "UNKNOWN"
    for tf in tfs:
        try:
            res = await _resolve_smc(services, symbol, tf, count=count, provider=provider, market=market)
            resolved_prov = res["provider"]
            resolved_mkt = res["market"]
        except HTTPException as exc:
            breakdown.append({"timeframe": tf, "available": False, "bars": 0, "error": str(exc.detail)})
            continue
        bars_cnt = int(res.get("bars_count") or 0)
        if bars_cnt < 20:
            breakdown.append({"timeframe": tf, "available": False, "bars": bars_cnt, "provider": res["provider"]})
            continue
        ext = res["external_trend"]
        if ext == "BULLISH":
            bull_count += 1
        elif ext == "BEARISH":
            bear_count += 1
        breakdown.append(
            {
                "timeframe": tf,
                "available": True,
                "bars": bars_cnt,
                "provider": res["provider"],
                "data_state": res["data_state"],
                "external_trend": ext,
                "internal_trend": res["internal_trend"],
                "active_order_blocks": sum(
                    1 for z in res["order_blocks"] if z["mitigation_state"] != "INVALIDATED"
                ),
                "active_fvgs": sum(
                    1 for z in res["fvg"] if z["mitigation_state"] != "INVALIDATED"
                ),
                "dealing_zone": (
                    res["premium_discount"]["current_zone"]
                    if res["premium_discount"]
                    else "UNKNOWN"
                ),
            }
        )
    return {
        "symbol": symbol,
        "provider": resolved_prov,
        "market": resolved_mkt,
        "timeframes": tfs,
        "conflicting": (bull_count > 0 and bear_count > 0),
        "dominant_structure": (
            "BULLISH" if bull_count > bear_count else ("BEARISH" if bear_count > bull_count else "NEUTRAL")
        ),
        "breakdown": breakdown,
        "calculated_at_utc": datetime.now(UTC).isoformat(),
    }


@router.get("/api/v1/smc/zones/{symbol}", tags=["SMC & Price Action"])
async def get_smc_zones(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    zone_type: str | None = None,
    active_only: bool = False,
    count: int = 250,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    res = await _resolve_smc(services, symbol, timeframe, count=count, provider=provider, market=market)
    zones = res["zones"]
    if zone_type:
        zones = [z for z in zones if z["zone_type"] == zone_type.upper()]
    if active_only:
        zones = [z for z in zones if z["mitigation_state"] != "INVALIDATED"]
    return {
        "symbol": res["symbol"],
        "provider": res["provider"],
        "market": res["market"],
        "timeframe": res["timeframe"],
        "count": len(zones),
        "zones": zones,
    }
