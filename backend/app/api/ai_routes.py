"""M11 AI/ML Engine, 15 Specialist Agents, Explainability, MLflow & Local RAG API."""

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.ai_engine.agents import AGENT_SPECS
from app.core.container import ServiceContainer, get_services

router = APIRouter()
ServicesDep = Annotated[ServiceContainer, Depends(get_services)]


class AnalyzeRequest(BaseModel):
    symbol: str
    timeframe: str = "M15"
    timeout_seconds: float = 5.0


class RAGIngestTextRequest(BaseModel):
    title: str
    text: str
    doc_type: str = "TXT"
    file_path: str | None = None


class RAGSearchRequest(BaseModel):
    query: str
    top_k: int = 4


@router.get("/api/v1/ai/overview", tags=["AI Engine (M11)"])
async def ai_overview(services: ServicesDep) -> dict[str, Any]:
    return services.ai_engine.overview()


@router.get("/api/v1/ai/regime/{symbol}", tags=["AI Engine (M11)"])
async def ai_regime(
    symbol: str,
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
) -> dict[str, Any]:
    c_list = services.ai_engine._get_candles(symbol, timeframe=timeframe)
    pred = services.ai_engine.regime_engine.predict(symbol, timeframe, c_list)
    services.ai_engine.latest_regimes[symbol] = pred
    return {
        "regime": pred.model_dump(mode="json"),
        "history": [
            r.model_dump(mode="json")
            for r in services.ai_engine.regime_engine.history.get(symbol, [])[-15:]
        ],
    }


@router.get("/api/v1/ai/trend-forecast/{symbol}", tags=["AI Engine (M11)"])
async def ai_trend_forecast(
    symbol: str,
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
    horizon_bars: int = Query(default=5, ge=1, le=50),
    model_family: str = Query(default="xgboost"),
) -> dict[str, Any]:
    c_list = services.ai_engine._get_candles(symbol, timeframe=timeframe)
    if len(c_list) < 60:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Insufficient OHLCV candles ({len(c_list)} < 60) for {symbol} {timeframe}.",
        )
    res = await services.ai_engine.evaluate_ml(
        symbol,
        timeframe=timeframe,
        candles=c_list,
        horizon_bars=horizon_bars,
        model_family=model_family,
    )
    return {
        "trend_forecast": res["trend"].model_dump(mode="json"),
        "calibration": res["calibration"].model_dump(mode="json"),
    }


@router.get("/api/v1/ai/volatility-forecast/{symbol}", tags=["AI Engine (M11)"])
async def ai_volatility_forecast(
    symbol: str,
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
    horizon_bars: int = Query(default=5, ge=1, le=50),
) -> dict[str, Any]:
    c_list = services.ai_engine._get_candles(symbol, timeframe=timeframe)
    vf = services.ai_engine.vol_engine.forecast(
        symbol, timeframe, c_list, horizon_bars=horizon_bars
    )
    services.ai_engine.latest_vols[symbol] = vf
    return {"volatility_forecast": vf.model_dump(mode="json")}


@router.get("/api/v1/ai/probabilities/{symbol}", tags=["AI Engine (M11)"])
async def ai_probabilities(
    symbol: str,
    services: ServicesDep,
) -> dict[str, Any]:
    cals = [
        c.model_dump(mode="json")
        for c in services.ai_engine.latest_calibrations.values()
        if c.symbol == symbol
    ]
    return {"symbol": symbol, "probabilities": cals}


@router.get("/api/v1/ai/calibration/{model_id}", tags=["AI Engine (M11)"])
async def ai_calibration(
    model_id: str,
    services: ServicesDep,
) -> dict[str, Any]:
    cal = services.ai_engine.latest_calibrations.get(model_id)
    if not cal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calibration not found.")
    return {"calibration": cal.model_dump(mode="json")}


@router.get("/api/v1/ai/anomalies/{symbol}", tags=["AI Engine (M11)"])
async def ai_anomalies(
    symbol: str,
    services: ServicesDep,
    timeframe: str = Query(default="M15"),
) -> dict[str, Any]:
    c_list = services.ai_engine._get_candles(symbol, timeframe=timeframe)
    evs = services.ai_engine.anomaly_engine.detect(symbol, timeframe, c_list)
    return {
        "symbol": symbol,
        "count": len(evs),
        "anomalies": [e.model_dump(mode="json") for e in evs],
    }


@router.get("/api/v1/ai/drift/{model_id}", tags=["AI Engine (M11)"])
async def ai_drift(
    model_id: str,
    services: ServicesDep,
) -> dict[str, Any]:
    rep = services.ai_engine.drift_engine.reports.get(model_id)
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Drift report not found.")
    return {"drift": rep.model_dump(mode="json")}


@router.get("/api/v1/ai/models", tags=["AI Engine (M11)"])
async def ai_models(services: ServicesDep) -> dict[str, Any]:
    return {
        "models": [m.model_dump(mode="json") for m in services.ai_engine.registry.models.values()]
    }


@router.get("/api/v1/ai/models/{model_id}", tags=["AI Engine (M11)"])
async def ai_model_detail(
    model_id: str,
    services: ServicesDep,
) -> dict[str, Any]:
    m = services.ai_engine.registry.models.get(model_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found.")
    return {"model": m.model_dump(mode="json")}


@router.post("/api/v1/ai/models/{model_id}/approve", tags=["AI Engine (M11)"])
async def ai_model_approve(
    model_id: str,
    services: ServicesDep,
) -> dict[str, Any]:
    m = services.ai_engine.registry.approve_for_production(model_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found.")
    return {"model": m.model_dump(mode="json")}


@router.post("/api/v1/ai/models/{model_id}/rollback", tags=["AI Engine (M11)"])
async def ai_model_rollback(
    model_id: str,
    services: ServicesDep,
) -> dict[str, Any]:
    m = services.ai_engine.registry.rollback_model(model_id)
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found.")
    return {"model": m.model_dump(mode="json")}


@router.get("/api/v1/ai/experiments", tags=["AI Engine (M11)"])
async def ai_experiments(services: ServicesDep) -> dict[str, Any]:
    return {"experiments": services.ai_engine.registry.experiments}


@router.get("/api/v1/ai/explainability/{prediction_id}", tags=["AI Engine (M11)"])
async def ai_explainability(
    prediction_id: str,
    services: ServicesDep,
) -> dict[str, Any]:
    rep = services.ai_engine.xai_engine.cache.get(prediction_id)
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Explanation not found.")
    return {"explainability": rep.model_dump(mode="json")}


# --- 15 Specialist Agents & LangGraph Endpoints ---


@router.get("/api/v1/agents", tags=["Specialist Agents (M11)"])
async def list_agents() -> dict[str, Any]:
    return {"count": len(AGENT_SPECS), "agents": AGENT_SPECS}


@router.get("/api/v1/agents/{agent_id}", tags=["Specialist Agents (M11)"])
async def get_agent_detail(
    agent_id: str,
    services: ServicesDep,
) -> dict[str, Any]:
    spec = next((a for a in AGENT_SPECS if a["agent_id"] == agent_id), None)
    if not spec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
    latest = None
    for run in reversed(list(services.ai_engine.latest_reports.values())):
        if agent_id in run.agent_reports:
            latest = run.agent_reports[agent_id].model_dump(mode="json")
            break
    return {"agent": spec, "latest_report": latest}


@router.post("/api/v1/agents/analyze", tags=["Specialist Agents (M11)"])
async def run_agents_analysis(
    payload: AnalyzeRequest,
    services: ServicesDep,
) -> dict[str, Any]:
    c_list = services.ai_engine._get_candles(payload.symbol, timeframe=payload.timeframe)
    if len(c_list) < 60:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Insufficient OHLCV candles ({len(c_list)} < 60) for {payload.symbol}.",
        )
    report = await services.ai_engine.run_full_intelligence(
        symbol=payload.symbol,
        timeframe=payload.timeframe,
        candles=c_list,
        timeout_seconds=payload.timeout_seconds,
    )
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    bias = str(getattr(report, "consensus_direction", None) or getattr(report, "direction", "NEUTRAL"))
    conf = round(float(getattr(report, "consensus_confidence", 0.0) or 0.0) * 100.0, 1)
    agent_cnt = len(getattr(report, "agent_reports", []) or [])
    summary = f"M11 {agent_cnt} AI agents analyzed {payload.symbol} {payload.timeframe}: consensus {bias} ({conf}%)."
    record_task_event(
        task_id=f"ai-{payload.symbol}-{uuid4().hex[:6]}",
        task_type="AI_RESEARCH",
        source_module="M11",
        action_name=f"15 Specialist AI Agents {payload.symbol} {payload.timeframe}",
        symbol=payload.symbol,
        timeframe=payload.timeframe,
        stage="COMPLETED",
        status="COMPLETED",
        result_summary=summary,
        speak_text=f"{payload.symbol} {payload.timeframe} par {agent_cnt} AI specialist agents ka analysis complete hai. Consensus {bias} with {conf}% confidence.",
        speak_text_en=summary,
        priority=SpeechPriority.HIGH,
        cooldown_sec=3.0,
    )
    return {"report": report.model_dump(mode="json")}


@router.get("/api/v1/agents/runs/{run_id}", tags=["Specialist Agents (M11)"])
async def get_agent_run(
    run_id: str,
    services: ServicesDep,
) -> dict[str, Any]:
    rep = services.ai_engine.latest_reports.get(run_id)
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")
    return {"report": rep.model_dump(mode="json")}


@router.get("/api/v1/agents/consensus/{run_id}", tags=["Specialist Agents (M11)"])
async def get_agent_consensus(
    run_id: str,
    services: ServicesDep,
) -> dict[str, Any]:
    rep = services.ai_engine.latest_reports.get(run_id)
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found.")
    return {
        "run_id": rep.report_id,
        "symbol": rep.symbol,
        "timeframe": rep.timeframe,
        "agreements": rep.agreements,
        "disagreements": rep.disagreements,
        "missing_data": rep.missing_data,
        "uncertainty_notes": rep.uncertainty_notes,
        "executable_order": rep.executable_order,
    }


# --- Local RAG Knowledge Base Endpoints ---


@router.get("/api/v1/rag/documents", tags=["Local RAG (M11)"])
async def rag_documents(services: ServicesDep) -> dict[str, Any]:
    return {
        "documents": [d.model_dump(mode="json") for d in services.ai_engine.rag.documents.values()]
    }


@router.post("/api/v1/rag/documents", tags=["Local RAG (M11)"])
async def rag_add_document(
    payload: RAGIngestTextRequest,
    services: ServicesDep,
) -> dict[str, Any]:
    if payload.file_path:
        doc = services.ai_engine.rag.ingest_file(Path(payload.file_path))
    else:
        doc = services.ai_engine.rag.ingest_text(
            title=payload.title, text=payload.text, doc_type=payload.doc_type
        )
    return {
        "document": doc.model_dump(mode="json"),
        "status": services.ai_engine.rag.status().model_dump(mode="json"),
    }


@router.post("/api/v1/rag/search", tags=["Local RAG (M11)"])
async def rag_search(
    payload: RAGSearchRequest,
    services: ServicesDep,
) -> dict[str, Any]:
    cites = services.ai_engine.rag.search(payload.query, top_k=payload.top_k)
    return {"count": len(cites), "citations": [c.model_dump(mode="json") for c in cites]}


@router.post("/api/v1/rag/reindex", tags=["Local RAG (M11)"])
async def rag_reindex(services: ServicesDep) -> dict[str, Any]:
    st = services.ai_engine.rag.reindex_all()
    return {"status": st.model_dump(mode="json")}


@router.delete("/api/v1/rag/documents/{document_id}", tags=["Local RAG (M11)"])
async def rag_delete_document(
    document_id: str,
    services: ServicesDep,
) -> dict[str, Any]:
    ok = services.ai_engine.rag.delete_document(document_id)
    if not ok:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return {"deleted": True, "document_id": document_id}


@router.get("/api/v1/rag/status", tags=["Local RAG (M11)"])
async def rag_status(services: ServicesDep) -> dict[str, Any]:
    return {"status": services.ai_engine.rag.status().model_dump(mode="json")}


# --- MLflow Endpoints ---


@router.get("/api/v1/mlflow/experiments", tags=["MLflow (M11)"])
async def mlflow_experiments(services: ServicesDep) -> dict[str, Any]:
    return {
        "experiments": [
            {
                "name": "M11_Trading_Intelligence",
                "tracking_dir": str(services.ai_engine.registry.tracking_dir),
            }
        ]
    }


@router.get("/api/v1/mlflow/runs", tags=["MLflow (M11)"])
async def mlflow_runs(services: ServicesDep) -> dict[str, Any]:
    return {"runs": services.ai_engine.registry.experiments}
