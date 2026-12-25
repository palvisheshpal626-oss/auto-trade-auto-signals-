"""M07 Buyer/Seller Intelligence & M08 Order Flow REST API Endpoints."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.core.container import ServiceContainer, get_services
from app.market_data.models import SUPPORTED_TIMEFRAMES, NormalizedCandle, NormalizedTick

router = APIRouter()
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


class OrderFlowAnalyzeRequest(BaseModel):
    timeframe: str = "M15"
    count: int = 120
    cvd_mode: str = "ROLLING"
    profile_type: str = "FIXED_RANGE"
    provider: str | None = None
    market: str | None = None
    candles: list[NormalizedCandle] | None = None
    ticks: list[NormalizedTick] | None = None


def _validate_tf(timeframe: str) -> str:
    tf = timeframe.upper()
    if tf not in SUPPORTED_TIMEFRAMES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported timeframe '{timeframe}'.",
        )
    return tf


async def _resolve_of(
    services: ServiceContainer,
    symbol: str,
    timeframe: str,
    count: int = 120,
    cvd_mode: str = "ROLLING",
    profile_type: str = "FIXED_RANGE",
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

    is_mt5 = resolved["provider"] == "mt5_broker_terminal"
    res = await services.order_flow.analyze(
        symbol=resolved["symbol"],
        timeframe=tf,
        candles=resolved["candles"],
        ticks=None if is_mt5 else [],
        count=count,
        cvd_mode=cvd_mode,
        profile_type=profile_type,
    )
    summary = dict(res.get("summary") or {})
    summary["provider"] = resolved["provider"]
    summary["provider_label"] = resolved["provider_label"]
    summary["market"] = resolved["market"]
    summary["volume_type"] = resolved["volume_type"]
    summary["data_state"] = resolved["data_state"]
    if not is_mt5:
        summary["data_source"] = resolved["provider"]
        summary["missing_information"] = [
            f"Historical tick stream not queried from MT5 for external provider '{resolved['provider']}'; candle-level approximation used."
        ]
    return {
        **res,
        "provider": resolved["provider"],
        "market": resolved["market"],
        "volume_type": resolved["volume_type"],
        "data_state": resolved["data_state"],
        "summary": summary,
    }


@router.post("/api/v1/order-flow/analyze/{symbol}", tags=["Order Flow"])
async def analyze_order_flow(
    symbol: str,
    payload: OrderFlowAnalyzeRequest,
    services: ServicesDep,
) -> dict[str, Any]:
    """Run full M07 + M08 analysis from resolved provider or supplied ticks/candles."""
    if payload.candles is not None:
        return await services.order_flow.analyze(
            symbol=symbol,
            timeframe=_validate_tf(payload.timeframe),
            candles=payload.candles,
            ticks=payload.ticks,
            count=payload.count,
            cvd_mode=payload.cvd_mode,
            profile_type=payload.profile_type,
        )
    return await _resolve_of(
        services,
        symbol,
        payload.timeframe,
        count=payload.count,
        cvd_mode=payload.cvd_mode,
        profile_type=payload.profile_type,
        provider=payload.provider,
        market=payload.market,
    )


@router.get("/api/v1/order-flow/overview/{symbol}", tags=["Order Flow"])
async def get_order_flow_overview(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    count: int = 120,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    return await _resolve_of(services, symbol, timeframe, count=count, provider=provider, market=market)


@router.get("/api/v1/order-flow/aggressor/{symbol}", tags=["Order Flow"])
async def get_order_flow_aggressor(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 120, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_of(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {
        "provider": res["provider"],
        "aggressor_flow": res["summary"]["aggressor_flow"],
        "classified_ticks_count": res["classified_ticks_count"],
        "sample": res["classified_ticks_sample"],
    }


@router.get("/api/v1/order-flow/delta/{symbol}", tags=["Order Flow"])
async def get_order_flow_delta(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 120, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_of(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"provider": res["provider"], "volume_delta": res["summary"]["volume_delta"]}


@router.get("/api/v1/order-flow/cvd/{symbol}", tags=["Order Flow"])
async def get_order_flow_cvd(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    mode: str = "ROLLING",
    count: int = 120,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    res = await _resolve_of(
        services, symbol, timeframe, count=count, cvd_mode=mode.upper(), provider=provider, market=market
    )
    return {"provider": res["provider"], "cvd": res["summary"]["cvd"]}


@router.get("/api/v1/order-flow/volume-profile/{symbol}", tags=["Order Flow"])
async def get_volume_profile(
    symbol: str,
    services: ServicesDep,
    timeframe: str = "M15",
    profile_type: str = "FIXED_RANGE",
    count: int = 120,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    res = await _resolve_of(
        services, symbol, timeframe, count=count, profile_type=profile_type.upper(), provider=provider, market=market
    )
    return {"provider": res["provider"], "volume_profile": res["summary"]["volume_profile"]}


@router.get("/api/v1/order-flow/poc/{symbol}", tags=["Order Flow"])
async def get_poc_levels(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 120, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_of(services, symbol, timeframe, count=count, provider=provider, market=market)
    vp = res["summary"]["volume_profile"]
    return {
        "symbol": symbol,
        "provider": res["provider"],
        "timeframe": timeframe.upper(),
        "poc": vp["poc"] if vp else None,
        "vah": vp["vah"] if vp else None,
        "val": vp["val"] if vp else None,
        "provenance": vp["data_provenance"] if vp else "UNAVAILABLE",
    }


@router.get("/api/v1/order-flow/footprint/{symbol}", tags=["Order Flow"])
async def get_footprint(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 120, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_of(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"provider": res["provider"], "footprints": res["footprints"]}


@router.get("/api/v1/order-flow/imbalances/{symbol}", tags=["Order Flow"])
async def get_imbalances(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 120, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_of(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"provider": res["provider"], "imbalances": res["imbalances"]}


@router.get("/api/v1/order-flow/absorption/{symbol}", tags=["Order Flow"])
async def get_absorption(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 120, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_of(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"provider": res["provider"], "absorption": res["absorption"]}


@router.get("/api/v1/order-flow/divergence/{symbol}", tags=["Order Flow"])
async def get_divergence(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 120, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_of(services, symbol, timeframe, count=count, provider=provider, market=market)
    return {"provider": res["provider"], "divergence": res["divergence"]}


@router.get("/api/v1/order-flow/dom/{symbol}", tags=["Order Flow"])
async def get_dom_analysis(symbol: str, services: ServicesDep) -> dict[str, Any]:
    dom_res = services.order_flow.dom_analyzer.analyze(symbol)
    return {
        "dom": dom_res["dom_snapshot"].model_dump(mode="json"),  # type: ignore[attr-defined]
        "imbalance": dom_res["imbalance"].model_dump(mode="json"),  # type: ignore[attr-defined]
    }


@router.get("/api/v1/order-flow/dom-imbalance/{symbol}", tags=["Order Flow"])
async def get_dom_imbalance(symbol: str, services: ServicesDep) -> dict[str, Any]:
    dom_res = services.order_flow.dom_analyzer.analyze(symbol)
    return {"dom_imbalance": dom_res["imbalance"].model_dump(mode="json")}  # type: ignore[attr-defined]


@router.get("/api/v1/order-flow/liquidity-walls/{symbol}", tags=["Order Flow"])
async def get_liquidity_walls(symbol: str, services: ServicesDep) -> dict[str, Any]:
    dom_res = services.order_flow.dom_analyzer.analyze(symbol)
    return {
        "liquidity_walls": [w.model_dump(mode="json") for w in dom_res["liquidity_walls"]]  # type: ignore[attr-defined]
    }


@router.get("/api/v1/order-flow/dom-sweeps/{symbol}", tags=["Order Flow"])
async def get_dom_sweeps(symbol: str, services: ServicesDep) -> dict[str, Any]:
    dom_res = services.order_flow.dom_analyzer.analyze(symbol)
    return {"dom_sweeps": [s.model_dump(mode="json") for s in dom_res["dom_sweeps"]]}  # type: ignore[attr-defined]


@router.get("/api/v1/order-flow/spoofing-heuristics/{symbol}", tags=["Order Flow"])
async def get_spoofing_heuristics(symbol: str, services: ServicesDep) -> dict[str, Any]:
    dom_res = services.order_flow.dom_analyzer.analyze(symbol)
    return {
        "spoofing_heuristics": [
            sp.model_dump(mode="json")
            for sp in dom_res["spoofing_heuristics"]  # type: ignore[attr-defined]
        ]
    }


@router.get("/api/v1/order-flow/multi-timeframe/{symbol}", tags=["Order Flow"])
async def get_order_flow_mtf(
    symbol: str,
    services: ServicesDep,
    timeframes: str = "H4,H1,M15,M5",
    count: int = 120,
    provider: str | None = None,
    market: str | None = None,
) -> dict[str, Any]:
    from datetime import UTC, datetime

    tfs = [_validate_tf(t.strip()) for t in timeframes.split(",") if t.strip()]
    breakdown: list[dict[str, Any]] = []
    resolved_prov = provider or "unresolved"
    resolved_mkt = market or "UNKNOWN"
    for tf in tfs:
        try:
            res = await _resolve_of(services, symbol, tf, count=count, provider=provider, market=market)
            resolved_prov = res["provider"]
            resolved_mkt = res["market"]
        except HTTPException as exc:
            breakdown.append({"timeframe": tf, "available": False, "bars": 0, "error": str(exc.detail)})
            continue
        sm = res["summary"]
        vp = sm.get("volume_profile")
        cvd = sm.get("cvd")
        breakdown.append(
            {
                "timeframe": tf,
                "available": bool(vp or cvd),
                "provider": res["provider"],
                "data_state": res["data_state"],
                "cvd": cvd.get("current_cvd") if isinstance(cvd, dict) else None,
                "price_cvd_relationship": cvd.get("price_cvd_relationship") if isinstance(cvd, dict) else None,
                "poc": vp.get("poc") if isinstance(vp, dict) else None,
                "vah": vp.get("vah") if isinstance(vp, dict) else None,
                "val": vp.get("val") if isinstance(vp, dict) else None,
                "provenance": sm.get("data_provenance"),
            }
        )
    return {
        "symbol": symbol,
        "provider": resolved_prov,
        "market": resolved_mkt,
        "timeframes": tfs,
        "breakdown": breakdown,
        "calculated_at_utc": datetime.now(UTC).isoformat(),
    }


@router.get("/api/v1/order-flow/data-quality/{symbol}", tags=["Order Flow"])
async def get_order_flow_data_quality(
    symbol: str, services: ServicesDep, timeframe: str = "M15", count: int = 120, provider: str | None = None, market: str | None = None
) -> dict[str, Any]:
    res = await _resolve_of(services, symbol, timeframe, count=count, provider=provider, market=market)
    summary = res["summary"]
    return {
        "symbol": symbol,
        "provider": res["provider"],
        "market": res["market"],
        "timeframe": timeframe.upper(),
        "data_source": summary["data_source"],
        "data_provenance": summary["data_provenance"],
        "dom_available": summary["dom_imbalance"]["available"],
        "missing_information": summary["missing_information"],
        "validity_status": summary["validity_status"],
    }
