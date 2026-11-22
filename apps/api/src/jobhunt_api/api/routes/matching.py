"""API endpoints for AI Job Matching, OpenRouter settings, and approved jobs."""

import contextlib
import json
import time
from datetime import UTC, datetime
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
_MODELS_CACHE_TTL = 3600.0


def get_settings_manager(request: Request) -> MatchingSettingsManager:
    manager: MatchingSettingsManager = request.app.state.matching_settings_manager
    return manager


def get_matching_engine(request: Request) -> JobMatchingBatchEngine:
    engine: JobMatchingBatchEngine = request.app.state.matching_batch_engine
    return engine


def get_resume_manager(request: Request) -> ResumeStorageManager:
    manager: ResumeStorageManager = request.app.state.resume_manager
    return manager


def get_repository(request: Request) -> JobHuntRepository:
    repo: JobHuntRepository = request.app.state.repository
    return repo


SettingsDep = Annotated[MatchingSettingsManager, Depends(get_settings_manager)]
EngineDep = Annotated[JobMatchingBatchEngine, Depends(get_matching_engine)]
ResumeDep = Annotated[ResumeStorageManager, Depends(get_resume_manager)]
RepoDep = Annotated[JobHuntRepository, Depends(get_repository)]


def _parse_json_list(val: object) -> list[Any]:
    if val:
        with contextlib.suppress(Exception):
            res = json.loads(str(val))
            if isinstance(res, list):
                return res
    return []


@router.get("/settings", response_model=MatchingSettingsPublic)
def get_matching_settings(manager: SettingsDep) -> MatchingSettingsPublic:
    settings = manager.get_settings()
    masked = ""
    if settings.openrouter_api_key:
        key = settings.openrouter_api_key
        masked = f"{key[:9]}••••••••••••{key[-4:]}" if len(key) >= 13 else "••••••••"
    return MatchingSettingsPublic(
        masked_api_key=masked,
        has_api_key=bool(settings.openrouter_api_key),
        selected_model=settings.selected_model,
        fallback_model=settings.fallback_model,
        concurrency=settings.concurrency,
        match_threshold=settings.match_threshold,
        updated_at=settings.updated_at,
    )


@router.post("/settings", response_model=MatchingSettingsPublic)
def update_matching_settings(
    update: MatchingSettingsUpdate,
    manager: SettingsDep,
    engine: EngineDep,
) -> MatchingSettingsPublic:
    if engine.is_running:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail="Cannot update settings while an AI matching sweep is in progress.",
        )
    try:
        manager.update_settings(update)
    except ValueError as exc:
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST, detail=str(exc)
        ) from exc
    return get_matching_settings(manager)


@router.post("/test-connection", response_model=ConnectionTestResponse)
async def test_openrouter_connection(
    payload: ConnectionTestRequest,
    manager: SettingsDep,
) -> ConnectionTestResponse:
    key_to_test = payload.api_key or manager.get_settings().openrouter_api_key
    if not key_to_test:
        return ConnectionTestResponse(
            status="ERROR",
            valid=False,
            message="No OpenRouter API key provided or currently saved.",
        )
    evaluator = OpenRouterEvaluator(api_key=key_to_test)
    valid, message = await evaluator.test_connection()
    status_str = "SUCCESS" if valid else "ERROR"
    return ConnectionTestResponse(status=status_str, valid=valid, message=message)


@router.get("/models", response_model=list[OpenRouterModelInfo])
async def list_openrouter_models(
    refresh: bool = False,
) -> list[OpenRouterModelInfo]:
    global _cached_models
    now = time.monotonic()
    if (
        not refresh
        and _cached_models[1]
        and (now - _cached_models[0]) < _MODELS_CACHE_TTL
    ):
        return _cached_models[1]

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get("https://openrouter.ai/api/v1/models")
            if resp.status_code == HTTPStatus.OK:
                raw_data = resp.json().get("data", [])
                models = parse_openrouter_models(raw_data)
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
    limit: int | None = Query(default=None, ge=1, le=100),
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


@router.post("/stop", status_code=HTTPStatus.OK)
def stop_matching_batch(engine: EngineDep) -> dict[str, str]:
    engine.request_stop()
    return {"status": "STOPPING", "message": "Graceful stop requested for batch."}


@router.get("/status", response_model=MatchingStatusResponse)
def get_matching_status(
    engine: EngineDep,
    manager: SettingsDep,
    resumes: ResumeDep,
    repo: RepoDep,
) -> MatchingStatusResponse:
    missing: list[str] = []
    has_resumes = bool(resumes.get_all_resumes())
    has_key = bool(manager.get_settings().openrouter_api_key)
    pending_count = len(repo.get_pending_ai_jobs())

    if not has_resumes:
        missing.append("At least 1 markdown resume is required.")
    if not has_key:
        missing.append("OpenRouter API key is not configured.")
    if pending_count == 0:
        missing.append("No pending jobs with enriched descriptions found.")

    can_run = len(missing) == 0 and not engine.is_running

    return MatchingStatusResponse(
        is_running=engine.is_running,
        pending_jobs_count=pending_count,
        can_run=can_run,
        missing_requirements=missing,
    )


@router.get("/approved-jobs", response_model=ApprovedJobsListResponse)
def list_approved_jobs(
    repo: RepoDep,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    min_score: int = Query(default=70, ge=0, le=100),
    is_applied: bool | None = Query(default=None),
    matched_slot: int | None = Query(default=None, ge=1, le=4),
) -> ApprovedJobsListResponse:
    rows = repo.get_approved_jobs(
        limit=limit,
        offset=offset,
        applied_only=is_applied,
        min_score=min_score,
        matched_slot=matched_slot,
    )
    total_count = repo.count_approved_jobs(
        applied_only=is_applied,
        min_score=min_score,
        matched_slot=matched_slot,
    )
    jobs = [
        ApprovedJobSummary(
            job_id=str(r["job_id"]),
            role=str(r["role"]),
            company=str(r.get("company") or ""),
            location=str(r.get("location") or ""),
            job_link=str(r["job_link"]),
            direct_job_link=(
                str(r["direct_job_link"]) if r.get("direct_job_link") else None
            ),
            date_posted=str(r.get("date_posted") or ""),
            is_remote=bool(r.get("is_remote", False)),
            matched_slot=int(cast(int, r["matched_resume_slot"])),
            matched_name=str(r["matched_resume_name"]),
            score=int(cast(int, r["match_score"])),
            rationale=str(r["match_rationale"]),
            salary_estimate=str(r.get("salary_estimate") or "Market Rate"),
            is_applied=bool(r.get("is_applied", 0)),
            applied_at=str(r["applied_at"]) if r.get("applied_at") else None,
            created_at=str(r["created_at"]),
        )
        for r in rows
    ]
    return ApprovedJobsListResponse(total_count=total_count, jobs=jobs)


@router.get("/approved-jobs/{job_id}", response_model=ApprovedJobDetailResponse)
def get_approved_job_detail(
    job_id: str,
    repo: RepoDep,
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
        company=str(row.get("company") or ""),
        location=str(row.get("location") or ""),
        job_link=str(row["job_link"]),
        direct_job_link=(
            str(row["direct_job_link"]) if row.get("direct_job_link") else None
        ),
        matched_slot=int(cast(int, row["matched_resume_slot"])),
        matched_name=str(row["matched_resume_name"]),
        score=int(cast(int, row["match_score"])),
        rationale=str(row["match_rationale"]),
        experience_required_range=str(
            row.get("experience_required_range") or "Not specified"
        ),
        top_matching_skills=_parse_json_list(row.get("top_matching_skills")),
        critical_gaps=_parse_json_list(row.get("critical_gaps")),
        salary_estimate=str(row.get("salary_estimate") or "Market Rate"),
        referral_message=str(row.get("referral_message") or ""),
        interview_prep_topics=_parse_json_list(row.get("interview_prep_topics")),
        interview_rounds=_parse_json_list(row.get("interview_rounds_json")),
        all_scores=_parse_json_list(row.get("all_scores_json")),
        is_applied=bool(row.get("is_applied", 0)),
        applied_at=str(row["applied_at"]) if row.get("applied_at") else None,
        created_at=str(row["created_at"]),
    )


@router.patch(
    "/approved-jobs/{job_id}/applied", response_model=JobAppliedUpdateResponse
)
def update_job_applied_status(
    job_id: str,
    update: JobAppliedUpdateRequest,
    repo: RepoDep,
) -> JobAppliedUpdateResponse:
    row = repo.get_approved_job(job_id)
    if not row:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND,
            detail=f"Approved job with ID '{job_id}' not found.",
        )
    applied_at = datetime.now(UTC).isoformat() if update.is_applied else None
    repo.toggle_job_applied(job_id, update.is_applied)
    return JobAppliedUpdateResponse(
        job_id=job_id,
        is_applied=update.is_applied,
        applied_at=applied_at,
    )
