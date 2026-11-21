"""API endpoints for AI Job Matching, OpenRouter settings, and approved jobs."""

import json
import time
from http import HTTPStatus
from typing import Annotated, Any, cast

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ...modules.collection.storage.repository import JobHuntRepository
from ...modules.matching.adapters.openrouter import OpenRouterEvaluator
from ...modules.matching.service import JobMatchingBatchEngine
from ...modules.matching.settings import (
    MatchingSettingsManager,
    MatchingSettingsPublic,
    MatchingSettingsUpdate,
)
from ...modules.resumes.service import ResumeStorageManager
from ..schemas.matching import (
    ApprovedJobDetailResponse,
    ApprovedJobsListResponse,
    ApprovedJobSummary,
    ConnectionTestRequest,
    ConnectionTestResponse,
    JobAppliedUpdateRequest,
    JobAppliedUpdateResponse,
    MatchingBatchResponse,
    MatchingStatusResponse,
    OpenRouterModelInfo,
    parse_openrouter_models,
)

router = APIRouter(prefix="/api/matching", tags=["matching"])

_cached_models: tuple[float, list[OpenRouterModelInfo]] = (0.0, [])
_parse_openrouter_models = parse_openrouter_models


def _opt_str(val: object | None) -> str | None:
    return str(val) if val else None


def get_settings_manager(request: Request) -> MatchingSettingsManager:
    return cast(
        MatchingSettingsManager, request.app.state.matching_settings_manager
    )


def get_matching_engine(request: Request) -> JobMatchingBatchEngine:
    return cast(JobMatchingBatchEngine, request.app.state.matching_batch_engine)


def get_repository(request: Request) -> JobHuntRepository:
    return cast(JobHuntRepository, request.app.state.repository)


def get_resume_manager(request: Request) -> ResumeStorageManager:
    return cast(ResumeStorageManager, request.app.state.resume_manager)


SettingsDep = Annotated[MatchingSettingsManager, Depends(get_settings_manager)]
EngineDep = Annotated[JobMatchingBatchEngine, Depends(get_matching_engine)]
RepoDep = Annotated[JobHuntRepository, Depends(get_repository)]
ResumeDep = Annotated[ResumeStorageManager, Depends(get_resume_manager)]


@router.get("/settings", response_model=MatchingSettingsPublic)
def get_matching_settings(manager: SettingsDep) -> MatchingSettingsPublic:
    return manager.get_public_settings()


@router.post("/settings", response_model=MatchingSettingsPublic)
def update_matching_settings(
    payload: MatchingSettingsUpdate,
    manager: SettingsDep,
    engine: EngineDep,
) -> MatchingSettingsPublic:
    if engine.is_running:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail="Cannot modify matching settings while batch is actively running.",
        )
    return manager.update_settings(payload)


@router.post("/test-connection", response_model=ConnectionTestResponse)
async def test_openrouter_connection(
    payload: ConnectionTestRequest,
    manager: SettingsDep,
) -> ConnectionTestResponse:
    target_key = (
        payload.api_key.strip()
        if (payload.api_key and payload.api_key.strip())
        else manager.get_settings().openrouter_api_key
    )
    if not target_key:
        return ConnectionTestResponse(
            status="error",
            valid=False,
            message="No OpenRouter API key provided or configured.",
        )
    evaluator = OpenRouterEvaluator(api_key=target_key)
    try:
        is_valid, msg = await evaluator.test_connection()
    finally:
        await evaluator.close()
    return ConnectionTestResponse(
        status="ok" if is_valid else "error",
        valid=is_valid,
        message=msg,
    )


@router.get("/models", response_model=list[OpenRouterModelInfo])
async def list_openrouter_models(
    refresh: bool = Query(False, description="Force fresh fetch"),
) -> list[OpenRouterModelInfo]:
    global _cached_models
    now = time.monotonic()
    if not refresh and _cached_models[1] and (now - _cached_models[0] < 3600.0):
        return _cached_models[1]

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get("https://openrouter.ai/api/v1/models")
            if resp.status_code == 200:
                data = resp.json().get("data", [])
                models = parse_openrouter_models(data)
                if models:
                    _cached_models = (now, models)
                    return models
    except Exception:
        pass

    return _cached_models[1] if _cached_models[1] else []


@router.post("/run", response_model=MatchingBatchResponse)
async def run_matching_batch(
    engine: EngineDep,
    manager: SettingsDep,
    resumes: ResumeDep,
    limit: int = Query(50, ge=1, le=500),
) -> MatchingBatchResponse:
    if engine.is_running:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail="An AI matching sweep is currently in progress.",
        )
    if not resumes.get_all_resumes():
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST,
            detail="Cannot start matching: upload at least 1 valid resume first.",
        )
    if not manager.get_settings().openrouter_api_key:
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST,
            detail="Cannot start matching: OpenRouter API key not configured.",
        )

    report = await engine.run_batch(limit=limit)
    status = "STOPPED" if engine._stop_requested else "COMPLETED"
    msg = (
        f"AI matching finished in {report.duration_seconds}s: "
        f"{report.total_processed} evaluated ({report.approved_count} approved, "
        f"{report.rejected_count} rejected)."
    )
    return MatchingBatchResponse(
        status=status,
        total_processed=report.total_processed,
        approved_count=report.approved_count,
        rejected_count=report.rejected_count,
        failed_count=report.failed_count,
        duration_seconds=report.duration_seconds,
        message=msg,
    )


@router.get("/status", response_model=MatchingStatusResponse)
def get_matching_status(
    engine: EngineDep,
    manager: SettingsDep,
    resumes: ResumeDep,
    repo: RepoDep,
) -> MatchingStatusResponse:
    pending_count = len(repo.get_pending_ai_jobs())
    has_key = bool(manager.get_settings().openrouter_api_key)
    has_resumes = len(resumes.get_all_resumes()) > 0
    missing: list[str] = []
    if not has_key:
        missing.append("OpenRouter API key is not configured in Settings.")
    if not has_resumes:
        missing.append("At least 1 markdown resume is required.")
    if pending_count == 0:
        missing.append("No pending enriched jobs with valid descriptions to evaluate.")

    can_run = (
        (not engine.is_running)
        and has_key
        and has_resumes
        and (pending_count > 0)
    )
    return MatchingStatusResponse(
        is_running=engine.is_running,
        pending_jobs_count=pending_count,
        can_run=can_run,
        missing_requirements=missing,
    )


@router.post("/stop")
def stop_matching_batch(engine: EngineDep) -> dict[str, str]:
    engine.request_stop()
    return {
        "status": "STOPPING",
        "message": "AI matching batch termination requested.",
    }


@router.get("/approved-jobs", response_model=ApprovedJobsListResponse)
def get_approved_jobs(
    repo: RepoDep,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    min_score: int = Query(70, ge=0, le=100),
    is_applied: bool | None = None,
    matched_slot: int | None = Query(None, ge=1, le=4),
) -> ApprovedJobsListResponse:
    total_count = repo.count_approved_jobs(
        applied_only=is_applied, min_score=min_score, matched_slot=matched_slot
    )
    rows = repo.get_approved_jobs(
        limit=limit,
        offset=offset,
        applied_only=is_applied,
        min_score=min_score,
        matched_slot=matched_slot,
    )
    summaries = [
        ApprovedJobSummary(
            job_id=str(r["job_id"]),
            role=str(r["role"]),
            company=str(r["company"]),
            location=str(r["location"]),
            job_link=str(r["job_link"]),
            direct_job_link=_opt_str(r.get("direct_job_link")),
            date_posted=_opt_str(r.get("date_posted")),
            is_remote=bool(r["is_remote"]),
            matched_slot=int(str(r["matched_resume_slot"])),
            matched_name=str(r["matched_resume_name"]),
            score=int(str(r["match_score"])),
            rationale=str(r["match_rationale"]),
            salary_estimate=str(r["salary_estimate"]),
            is_applied=bool(r["is_applied"]),
            applied_at=_opt_str(r.get("applied_at")),
            created_at=str(r["created_at"]),
        )
        for r in rows
    ]
    return ApprovedJobsListResponse(total_count=total_count, jobs=summaries)


@router.get("/approved-jobs/{job_id}", response_model=ApprovedJobDetailResponse)
def get_approved_job_detail(
    job_id: str, repo: RepoDep
) -> ApprovedJobDetailResponse:
    row = repo.get_approved_job(job_id)
    if not row:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND,
            detail=f"Approved job with ID '{job_id}' not found.",
        )
    return ApprovedJobDetailResponse(
        job_id=str(row["job_id"]),
        role=str(row["role"]),
        company=str(row["company"]),
        location=str(row["location"]),
        job_link=str(row["job_link"]),
        direct_job_link=_opt_str(row.get("direct_job_link")),
        matched_slot=int(str(row["matched_resume_slot"])),
        matched_name=str(row["matched_resume_name"]),
        score=int(str(row["match_score"])),
        rationale=str(row["match_rationale"]),
        experience_required_range=str(row["experience_required_range"]),
        top_matching_skills=_safe_json_loads(row.get("top_matching_skills"), []),
        critical_gaps=_safe_json_loads(row.get("critical_gaps"), []),
        salary_estimate=str(row["salary_estimate"]),
        referral_message=str(row.get("referral_message") or ""),
        interview_prep_topics=_safe_json_loads(
            row.get("interview_prep_topics"), []
        ),
        interview_rounds=_safe_json_loads(row.get("interview_rounds_json"), []),
        all_scores=_safe_json_loads(row.get("all_scores_json"), []),
        is_applied=bool(row["is_applied"]),
        applied_at=_opt_str(row.get("applied_at")),
        created_at=str(row["created_at"]),
    )


@router.patch(
    "/approved-jobs/{job_id}/applied",
    response_model=JobAppliedUpdateResponse,
)
def toggle_job_applied_status(
    job_id: str,
    payload: JobAppliedUpdateRequest,
    repo: RepoDep,
) -> JobAppliedUpdateResponse:
    updated = repo.toggle_job_applied(job_id, payload.is_applied)
    if not updated:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND,
            detail=f"Approved job with ID '{job_id}' not found.",
        )
    row = repo.get_approved_job(job_id)
    applied_at = _opt_str(row.get("applied_at")) if row else None
    return JobAppliedUpdateResponse(
        job_id=job_id,
        is_applied=payload.is_applied,
        applied_at=applied_at,
    )


def _safe_json_loads(raw: Any, default: Any) -> Any:
    if not raw or not isinstance(raw, str):
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default
