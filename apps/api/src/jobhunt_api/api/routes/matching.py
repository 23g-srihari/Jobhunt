"""API endpoints for AI Job Matching and OpenRouter configuration."""

import contextlib
import time
from http import HTTPStatus
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ...modules.collection.observability import LogEvent
from ...modules.collection.orchestrator.validators import format_diagnostic_error
from ...modules.collection.storage.repository import JobHuntRepository
from ...modules.matching.adapters.openrouter import OpenRouterEvaluator
from ...modules.matching.service import JobMatchingBatchEngine
from ...modules.matching.settings import (
    MatchingSettingsManager,
    MatchingSettingsPublic,
    MatchingSettingsUpdate,
)
from ...modules.resumes.service import ResumeStorageManager
from ..schemas.approved_jobs import MatchingTelemetryResponse
from ..schemas.matching import (
    ConnectionTestRequest,
    ConnectionTestResponse,
    MatchingBatchResponse,
    MatchingStatusResponse,
    OpenRouterModelInfo,
    parse_openrouter_models,
)
from .approved_jobs import router as approved_jobs_router
from .logs import BroadcasterDep
from .matching_usage import router as matching_usage_router

router = APIRouter(prefix="/api/matching", tags=["matching"])
router.include_router(approved_jobs_router)
router.include_router(matching_usage_router)

_cached_models: tuple[float, list[OpenRouterModelInfo]] = (0.0, [])
_MODELS_CACHE_TTL = 3600.0


def get_cached_free_model_ids() -> list[str]:
    """Return cached live free OpenRouter model IDs when catalog is warm."""
    return [m.id for m in _cached_models[1] if m.is_free]


def get_settings_manager(request: Request) -> MatchingSettingsManager:
    """Extract the matching settings manager from application state."""
    manager: MatchingSettingsManager = request.app.state.matching_settings_manager
    return manager


def get_matching_engine(request: Request) -> JobMatchingBatchEngine:
    """Extract the AI matching batch engine from application state."""
    engine: JobMatchingBatchEngine = request.app.state.matching_batch_engine
    return engine


def get_resume_manager(request: Request) -> ResumeStorageManager:
    """Extract the resume manager from application state."""
    manager: ResumeStorageManager = request.app.state.resume_manager
    return manager


def get_repository(request: Request) -> JobHuntRepository:
    """Extract the SQLite repository from application state."""
    repo: JobHuntRepository = request.app.state.repository
    return repo


SettingsDep = Annotated[MatchingSettingsManager, Depends(get_settings_manager)]
EngineDep = Annotated[JobMatchingBatchEngine, Depends(get_matching_engine)]
ResumeDep = Annotated[ResumeStorageManager, Depends(get_resume_manager)]
RepoDep = Annotated[JobHuntRepository, Depends(get_repository)]


def _emit_matching_route_log(
    repo: JobHuntRepository,
    broadcaster: BroadcasterDep,
    level: str,
    message: str,
) -> None:
    with contextlib.suppress(Exception):
        broadcaster.publish(LogEvent(level=level, source="AI_MATCHER", message=message))
    with contextlib.suppress(Exception):
        repo.save_log(level=level, source="AI_MATCHER", message=message)


@router.get("/settings", response_model=MatchingSettingsPublic)
def get_matching_settings(manager: SettingsDep) -> MatchingSettingsPublic:
    """Return non-sensitive AI matching settings and masked API key."""
    settings = manager.get_settings()
    masked = ""
    if settings.openrouter_api_key:
        key = settings.openrouter_api_key
        masked = f"{key[:9]}••••••••••••{key[-4:]}" if len(key) >= 13 else "••••••••"
    is_avail = True
    if _cached_models[1]:
        is_avail = any(m.id == settings.selected_model for m in _cached_models[1])
    return MatchingSettingsPublic(
        masked_api_key=masked,
        has_api_key=bool(settings.openrouter_api_key),
        selected_model=settings.selected_model,
        fallback_model=settings.fallback_model,
        hybrid_mode_enabled=settings.hybrid_mode_enabled,
        concurrency=settings.concurrency,
        match_threshold=settings.match_threshold,
        updated_at=settings.updated_at,
        is_model_available=is_avail,
    )


@router.post("/settings", response_model=MatchingSettingsPublic)
def update_matching_settings(
    update: MatchingSettingsUpdate,
    manager: SettingsDep,
    engine: EngineDep,
    repo: RepoDep,
    broadcaster: BroadcasterDep,
) -> MatchingSettingsPublic:
    """Persist AI matching settings updates."""
    if engine.is_running:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail="Cannot update settings while an AI matching sweep is in progress.",
        )
    try:
        updated = manager.update_settings(update)
    except ValueError as exc:
        _emit_matching_route_log(
            repo,
            broadcaster,
            "WARNING",
            f"Rejected AI matching settings update: {exc}",
        )
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST, detail=str(exc)
        ) from exc
    _emit_matching_route_log(
        repo,
        broadcaster,
        "INFO",
        f"Updated AI matching settings (model={updated.selected_model}, "
        f"hybrid={updated.hybrid_mode_enabled}, "
        f"threshold={updated.match_threshold}%, concurrency={updated.concurrency}).",
    )
    return get_matching_settings(manager)


@router.post("/test-connection", response_model=ConnectionTestResponse)
async def test_openrouter_connection(
    payload: ConnectionTestRequest,
    manager: SettingsDep,
    repo: RepoDep,
    broadcaster: BroadcasterDep,
) -> ConnectionTestResponse:
    """Verify OpenRouter API key connectivity."""
    key_to_test = payload.api_key or manager.get_settings().openrouter_api_key
    if not key_to_test:
        msg = "No OpenRouter API key provided or currently saved."
        _emit_matching_route_log(
            repo, broadcaster, "WARNING", f"OpenRouter connection test: {msg}"
        )
        return ConnectionTestResponse(status="ERROR", valid=False, message=msg)
    evaluator = OpenRouterEvaluator(api_key=key_to_test)
    valid, message = await evaluator.test_connection()
    _emit_matching_route_log(
        repo,
        broadcaster,
        "INFO" if valid else "WARNING",
        f"OpenRouter connection test: {message}",
    )
    status_str = "SUCCESS" if valid else "ERROR"
    return ConnectionTestResponse(status=status_str, valid=valid, message=message)


@router.get("/models", response_model=list[OpenRouterModelInfo])
async def list_openrouter_models(
    refresh: bool = False,
) -> list[OpenRouterModelInfo]:
    """Return cached or freshly fetched OpenRouter text models."""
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
    repo: RepoDep,
    broadcaster: BroadcasterDep,
    limit: int | None = Query(default=None, ge=1, le=100),
) -> MatchingBatchResponse:
    """Trigger an AI matching evaluation batch for pending enriched jobs."""
    if engine.is_running:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail="An AI matching sweep is currently in progress.",
        )
    if not resumes.get_all_resumes():
        detail = "Cannot start matching: upload at least 1 valid resume first."
        _emit_matching_route_log(repo, broadcaster, "WARNING", detail)
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail=detail)
    if not manager.get_settings().openrouter_api_key:
        detail = "Cannot start matching: OpenRouter API key not configured."
        _emit_matching_route_log(repo, broadcaster, "WARNING", detail)
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail=detail)
    selected_model = manager.get_settings().selected_model
    if _cached_models[1] and not any(m.id == selected_model for m in _cached_models[1]):
        detail = (
            f"Cannot start matching: model '{selected_model}' is no longer "
            "available on OpenRouter. Please select an active model in Settings."
        )
        _emit_matching_route_log(repo, broadcaster, "WARNING", detail)
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail=detail)

    try:
        report = await engine.run_batch(limit=limit)
    except Exception as exc:
        err = f"Manual AI matching batch failed: {format_diagnostic_error(exc)}"
        _emit_matching_route_log(repo, broadcaster, "ERROR", err)
        raise HTTPException(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            detail=err,
        ) from exc
    if report.total_processed == 0 and not engine._stop_requested:
        _emit_matching_route_log(
            repo,
            broadcaster,
            "INFO",
            "Manual AI matching skipped: 0 enriched jobs pending evaluation.",
        )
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
    """Request a graceful stop for the active AI matching batch."""
    engine.request_stop()
    return {"status": "STOPPING", "message": "Graceful stop requested for batch."}


@router.get("/telemetry", response_model=MatchingTelemetryResponse)
def get_matching_telemetry(
    manager: SettingsDep,
    repo: RepoDep,
) -> MatchingTelemetryResponse:
    """Return aggregate raw job count and approved pipeline telemetry."""
    threshold = manager.get_settings().match_threshold
    counts = repo.get_matching_telemetry(match_threshold=threshold)
    return MatchingTelemetryResponse(
        raw_jobs_found=counts["raw_jobs_found"],
        approved_jobs_total=counts["approved_jobs_total"],
        high_quality_count=counts["high_quality_count"],
        match_threshold=threshold,
        tailored_count=counts["tailored_count"],
        applied_count=counts["applied_count"],
        interviews_count=counts["interviews_count"],
        accepted_count=counts["accepted_count"],
        rejected_count=counts["rejected_count"],
        ghosted_count=counts["ghosted_count"],
    )


@router.get("/status", response_model=MatchingStatusResponse)
def get_matching_status(
    engine: EngineDep,
    manager: SettingsDep,
    resumes: ResumeDep,
    repo: RepoDep,
) -> MatchingStatusResponse:
    """Return matching engine readiness and pending job count."""
    missing: list[str] = []
    has_resumes = bool(resumes.get_all_resumes())
    has_key = bool(manager.get_settings().openrouter_api_key)
    pending_count = len(repo.get_pending_ai_jobs())
    selected_model = manager.get_settings().selected_model

    if not has_resumes:
        missing.append("At least 1 markdown resume is required.")
    if not has_key:
        missing.append("OpenRouter API key is not configured.")
    if _cached_models[1] and not any(m.id == selected_model for m in _cached_models[1]):
        missing.append(
            f"Selected model '{selected_model}' is no longer available on OpenRouter. "
            "Please select an active model in Settings."
        )
    if pending_count == 0:
        missing.append("No pending jobs with enriched descriptions found.")

    can_run = len(missing) == 0 and not engine.is_running

    return MatchingStatusResponse(
        is_running=engine.is_running,
        pending_jobs_count=pending_count,
        can_run=can_run,
        missing_requirements=missing,
    )
