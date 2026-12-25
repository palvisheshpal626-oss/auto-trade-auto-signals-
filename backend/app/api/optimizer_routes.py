"""FastAPI routes for M16 Advanced AI Strategy Parameter Optimizer (Optuna)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from app.research.optimizer.engine import OptunaOptimizerEngine
from app.research.optimizer.models import OptimizerStudyConfig

router = APIRouter(prefix="/api/v1/optimizer", tags=["M16 Parameter Optimizer"])


def _opt(request: Request) -> OptunaOptimizerEngine:
    return request.app.state.services.optimizer


class CreateStudyPayload(BaseModel):
    config: OptimizerStudyConfig
    run_sync: bool = False
    candles: list[dict[str, Any]] | None = None


class StartResumePayload(BaseModel):
    additional_trials: int = Field(default=5, ge=1, le=200)
    candles: list[dict[str, Any]] | None = None


class CompareStudiesPayload(BaseModel):
    study_ids: list[str] | None = None


class ValidateCandidatePayload(BaseModel):
    action: str = "APPROVE_FOR_PAPER"  # APPROVE_FOR_PAPER | REJECT


@router.get("/overview")
async def get_optimizer_overview(request: Request) -> dict[str, Any]:
    return _opt(request).overview()


@router.post("/studies")
async def create_study(request: Request, payload: CreateStudyPayload) -> dict[str, Any]:
    from uuid import uuid4
    from app.voice.speech_queue import SpeechPriority, record_task_event

    eng = _opt(request)
    cfg = payload.config
    if payload.run_sync:
        res = await eng.run_study(cfg, provided_candles=payload.candles)
        best_val = getattr(res, "best_objective_value", None)
        trials = int(getattr(res, "completed_trials", 0) or 0)
        summary = f"Optimizer {cfg.strategy_id} on {cfg.symbol}: {trials} trials, best score {best_val}."
        record_task_event(
            task_id=f"opt-{cfg.symbol}-{uuid4().hex[:6]}",
            task_type="OPTIMIZER",
            source_module="M16",
            action_name=f"Optuna Optimization {cfg.strategy_id} ({cfg.symbol})",
            symbol=cfg.symbol,
            timeframe=cfg.timeframe,
            stage="COMPLETED",
            status="COMPLETED",
            result_summary=summary,
            speak_text=f"{cfg.symbol} par {cfg.strategy_id} parameter optimization complete. {trials} trials mein best objective {best_val} mila.",
            speak_text_en=summary,
            priority=SpeechPriority.HIGH,
            cooldown_sec=2.0,
        )
        return res.model_dump()
    res = eng.create_study(cfg)
    return res.model_dump()


@router.get("/studies")
async def list_studies(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    return [s.model_dump() for s in _opt(request).list_studies(limit=limit)]


@router.get("/studies/{study_id}")
async def get_study(request: Request, study_id: str) -> dict[str, Any]:
    st = _opt(request).get_study(study_id)
    if st is None:
        raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
    return st.model_dump()


@router.post("/studies/{study_id}/start")
async def start_study(
    request: Request,
    study_id: str,
    payload: StartResumePayload | None = None,
) -> dict[str, Any]:
    try:
        st = await _opt(request).start_study_async(
            study_id, provided_candles=payload.candles if payload else None
        )
        return st.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/studies/{study_id}/cancel")
async def cancel_study(request: Request, study_id: str) -> dict[str, Any]:
    st = _opt(request).cancel_study(study_id)
    if st is None:
        raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
    return st.model_dump()


@router.post("/studies/{study_id}/resume")
async def resume_study(
    request: Request,
    study_id: str,
    payload: StartResumePayload | None = None,
) -> dict[str, Any]:
    try:
        st = await _opt(request).resume_study(
            study_id,
            additional_trials=payload.additional_trials if payload else 5,
            provided_candles=payload.candles if payload else None,
        )
        return st.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/studies/{study_id}/trials")
async def get_study_trials(request: Request, study_id: str) -> list[dict[str, Any]]:
    st = _opt(request).get_study(study_id)
    if st is None:
        raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
    return [t.model_dump() for t in st.trials]


@router.get("/studies/{study_id}/best-trials")
async def get_best_trials(request: Request, study_id: str) -> list[dict[str, Any]]:
    st = _opt(request).get_study(study_id)
    if st is None:
        raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
    best_set = set(st.pareto_trial_ids)
    if st.best_trial_id:
        best_set.add(st.best_trial_id)
    return [t.model_dump() for t in st.trials if t.trial_id in best_set]


@router.get("/studies/{study_id}/pareto")
async def get_pareto_front(request: Request, study_id: str) -> list[dict[str, Any]]:
    st = _opt(request).get_study(study_id)
    if st is None:
        raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
    pareto_set = set(st.pareto_trial_ids)
    return [t.model_dump() for t in st.trials if t.trial_id in pareto_set]


@router.get("/studies/{study_id}/walk-forward")
async def get_study_walk_forward(request: Request, study_id: str) -> list[dict[str, Any]]:
    st = _opt(request).get_study(study_id)
    if st is None:
        raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
    return [f.model_dump() for f in st.walk_forward_folds]


@router.get("/studies/{study_id}/stability")
async def get_study_stability(request: Request, study_id: str) -> dict[str, Any]:
    st = _opt(request).get_study(study_id)
    if st is None:
        raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
    if st.best_candidate and st.best_candidate.stability_report:
        return st.best_candidate.stability_report.model_dump()
    return {"study_id": study_id, "stability_report": None}


@router.get("/studies/{study_id}/robustness")
async def get_study_robustness(request: Request, study_id: str) -> dict[str, Any]:
    st = _opt(request).get_study(study_id)
    if st is None:
        raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
    if st.best_candidate:
        return {
            "study_id": study_id,
            "monte_carlo": st.best_candidate.monte_carlo.model_dump()
            if st.best_candidate.monte_carlo
            else None,
            "overfitting_report": st.best_candidate.overfitting_report.model_dump()
            if st.best_candidate.overfitting_report
            else None,
        }
    return {"study_id": study_id, "monte_carlo": None, "overfitting_report": None}


@router.get("/studies/{study_id}/export/csv")
async def export_study_trials_csv(request: Request, study_id: str) -> Response:
    csv_text = _opt(request).export_trials_csv(study_id)
    if csv_text is None:
        raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={study_id}_trials.csv"},
    )


@router.post("/compare")
async def compare_studies(request: Request, payload: CompareStudiesPayload) -> list[dict[str, Any]]:
    return _opt(request).compare_studies(payload.study_ids)


@router.get("/strategies/{strategy_id}/parameters")
async def get_strategy_parameters_schema(request: Request, strategy_id: str) -> dict[str, Any]:
    schema = _opt(request).get_strategy_search_space(strategy_id)
    if schema is None:
        raise HTTPException(status_code=404, detail=f"Strategy '{strategy_id}' not found.")
    return schema.model_dump()


@router.get("/strategies/{strategy_id}/versions")
async def get_strategy_versions(request: Request, strategy_id: str) -> list[dict[str, Any]]:
    return [c.model_dump() for c in _opt(request).list_candidates(strategy_id=strategy_id)]


@router.post("/candidates/{candidate_id}/validate")
async def validate_candidate(
    request: Request,
    candidate_id: str,
    payload: ValidateCandidatePayload,
) -> dict[str, Any]:
    cand = _opt(request).validate_candidate(candidate_id, action=payload.action)
    if cand is None:
        raise HTTPException(status_code=404, detail=f"Candidate '{candidate_id}' not found.")
    return cand.model_dump()


@router.get("/candidates/{candidate_id}")
async def get_candidate(request: Request, candidate_id: str) -> dict[str, Any]:
    cand = _opt(request).get_candidate(candidate_id)
    if cand is None:
        raise HTTPException(status_code=404, detail=f"Candidate '{candidate_id}' not found.")
    return cand.model_dump()
