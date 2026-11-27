"""API routes for collection triggering, scheduler control, and jobs retrieval."""

import contextlib
from http import HTTPStatus
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from ...modules.collection.observability import LogEvent
from ...modules.collection.orchestrator import (
    BlackoutBlockedError,
    ConfigurationLimitExceededError,
    CrawlRunOutcome,
    MasterCollectionOrchestrator,
    NoActiveBatchesError,
    NoResumesConfiguredError,
    OrchestratorBusyError,
    SchedulerControlResponse,
)
from ...modules.collection.orchestrator.bootstrap import has_configured_ai_key
from ...modules.collection.orchestrator.validators import (
    format_diagnostic_error,
    inspect_readiness,
    validate_pipeline_preconditions,
)
from ...modules.collection.runners import EnrichmentRunReport
from ...modules.collection.storage import JobHuntRepository
from ...modules.resumes import ResumeStorageManager

router = APIRouter(tags=["orchestrator"])


class StartReadinessResponse(BaseModel):
    """System start readiness check for the UI start button."""

    can_start: bool
    total_resumes: int
    active_batches: int
    missing_requirements: list[str]
    has_ai_key: bool = False
    total_units: int = 0
    bootstrapped_units: int = 0
    pending_bootstrap_units: int = 0
    is_bootstrap_complete: bool = False
    scheduler_active: bool = False
    is_running: bool = False
    active_phase: str = "IDLE"
    active_mode: str = "NONE"


def get_orchestrator(request: Request) -> MasterCollectionOrchestrator:
    """Extract orchestrator from FastAPI application state."""
    return cast(MasterCollectionOrchestrator, request.app.state.orchestrator)


def get_repository(request: Request) -> JobHuntRepository:
    """Extract repository from FastAPI application state."""
    return cast(JobHuntRepository, request.app.state.repository)


def get_resume_manager(request: Request) -> ResumeStorageManager:
    """Extract resume manager from FastAPI application state."""
    return cast(ResumeStorageManager, request.app.state.resume_manager)


OrchestratorDep = Annotated[MasterCollectionOrchestrator, Depends(get_orchestrator)]
RepositoryDep = Annotated[JobHuntRepository, Depends(get_repository)]
ResumeManagerDep = Annotated[ResumeStorageManager, Depends(get_resume_manager)]


def _emit_route_log(
    orchestrator: MasterCollectionOrchestrator,
    level: str,
    source: str,
    message: str,
) -> None:
    broadcaster = getattr(orchestrator, "_broadcaster", None)
    repo = getattr(orchestrator, "_repo", None)
    if broadcaster is not None:
        with contextlib.suppress(Exception):
            broadcaster.publish(LogEvent(level=level, source=source, message=message))
    if repo is not None:
        with contextlib.suppress(Exception):
            repo.save_log(level=level, source=source, message=message)


def _verify_pipeline_readiness(
    orchestrator: MasterCollectionOrchestrator,
    resume_mgr: ResumeStorageManager,
    action_label: str = "pipeline",
) -> None:
    try:
        validate_pipeline_preconditions(resume_mgr, orchestrator._profile_service)
    except (
        NoResumesConfiguredError,
        NoActiveBatchesError,
        ConfigurationLimitExceededError,
    ) as exc:
        _emit_route_log(
            orchestrator,
            "WARNING",
            "ORCHESTRATOR",
            f"Pre-flight check blocked {action_label}: {exc}",
        )
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get(
    "/api/system/readiness",
    response_model=StartReadinessResponse,
    status_code=HTTPStatus.OK,
    summary="Check setup, bootstrap progress, and running status",
)
def get_start_readiness(
    request: Request,
    orchestrator: OrchestratorDep,
    resume_mgr: ResumeManagerDep,
) -> StartReadinessResponse:
    """Inspect resumes, target roles, AI key, bootstrap progress, and state."""
    resumes_count, _, batches_count, missing = inspect_readiness(
        resume_mgr, orchestrator._profile_service
    )
    summary = orchestrator.get_bootstrap_summary()
    settings_mgr = getattr(request.app.state, "matching_settings_manager", None)
    return StartReadinessResponse(
        can_start=len(missing) == 0,
        total_resumes=resumes_count,
        active_batches=batches_count,
        missing_requirements=missing,
        has_ai_key=has_configured_ai_key(settings_mgr),
        total_units=summary.total_units,
        bootstrapped_units=summary.bootstrapped_units,
        pending_bootstrap_units=summary.pending_bootstrap_units,
        is_bootstrap_complete=summary.is_bootstrap_complete,
        scheduler_active=orchestrator.is_scheduler_active,
        is_running=orchestrator.is_running,
        active_phase=orchestrator.active_phase,
        active_mode=orchestrator.active_mode,
    )


@router.post(
    "/api/collect/bootstrap",
    response_model=SchedulerControlResponse,
    status_code=HTTPStatus.ACCEPTED,
    summary="Launch async 15-day bootstrap pipeline in background",
)
async def start_bootstrap_pipeline(
    orchestrator: OrchestratorDep,
    resume_mgr: ResumeManagerDep,
    results_wanted: int = Query(default=20, ge=1, le=100),
) -> SchedulerControlResponse:
    """Validate prerequisites and run 15-day bootstrap -> enrich -> AI match."""
    _verify_pipeline_readiness(orchestrator, resume_mgr, action_label="bootstrap")
    try:
        return await orchestrator.start_bootstrap_run(results_wanted=results_wanted)
    except OrchestratorBusyError as exc:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail=str(exc),
        ) from exc


@router.post(
    "/api/collect/run",
    response_model=CrawlRunOutcome,
    status_code=HTTPStatus.OK,
    summary="Trigger immediate crawl sweep across all active batches",
)
async def run_collection_now(
    orchestrator: OrchestratorDep,
    resume_mgr: ResumeManagerDep,
    ignore_blackout: bool = Query(default=False),
    results_wanted: int = Query(default=20, ge=1, le=100),
) -> CrawlRunOutcome:
    """Run full collection sweep with duplicate check, logging, and SQLite save."""
    _verify_pipeline_readiness(orchestrator, resume_mgr, action_label="sweep")
    try:
        return await orchestrator.run_collection(
            ignore_blackout=ignore_blackout,
            results_wanted=results_wanted,
        )
    except OrchestratorBusyError as exc:
        _emit_route_log(
            orchestrator,
            "WARNING",
            "ORCHESTRATOR",
            f"Manual sweep request ignored: {exc}",
        )
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail=str(exc),
        ) from exc
    except BlackoutBlockedError as exc:
        raise HTTPException(
            status_code=HTTPStatus.FORBIDDEN,
            detail=str(exc),
        ) from exc
    except (
        NoActiveBatchesError,
        NoResumesConfiguredError,
        ConfigurationLimitExceededError,
    ) as exc:
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post(
    "/api/scheduler/start",
    response_model=SchedulerControlResponse,
    status_code=HTTPStatus.OK,
    summary="Start daily 5-slot background scheduler loop",
)
async def start_scheduler_loop(
    orchestrator: OrchestratorDep,
    resume_mgr: ResumeManagerDep,
) -> SchedulerControlResponse:
    """Enable daily crawl loop respecting blackouts and jitter."""
    _verify_pipeline_readiness(orchestrator, resume_mgr, action_label="scheduler")
    try:
        return await orchestrator.start_scheduler()
    except OrchestratorBusyError as exc:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail=str(exc),
        ) from exc


@router.post(
    "/api/scheduler/stop",
    response_model=SchedulerControlResponse,
    status_code=HTTPStatus.OK,
    summary="Stop daily background scheduler loop",
)
async def stop_scheduler_loop(
    orchestrator: OrchestratorDep,
) -> SchedulerControlResponse:
    """Halt background scheduler loop cleanly."""
    return await orchestrator.stop_scheduler()


@router.get(
    "/api/scheduler/status",
    response_model=SchedulerControlResponse,
    status_code=HTTPStatus.OK,
    summary="Inspect daily scheduler status and next slot countdown",
)
def get_scheduler_status(
    orchestrator: OrchestratorDep,
) -> SchedulerControlResponse:
    """Inspect scheduler active state, action, and next slot countdown."""
    return orchestrator.get_scheduler_status()


@router.get(
    "/api/jobs",
    response_model=list[dict[str, object]],
    status_code=HTTPStatus.OK,
    summary="Retrieve discovered jobs from SQLite for Tauri table",
)
def get_discovered_jobs(
    repo: RepositoryDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, object]]:
    """Query recent discovered jobs from SQLite."""
    return repo.get_jobs(limit=limit)


@router.post(
    "/api/enrich/run",
    response_model=EnrichmentRunReport,
    status_code=HTTPStatus.OK,
    summary="Trigger description enrichment for jobs needing full descriptions",
)
async def run_enrichment_now(
    orchestrator: OrchestratorDep,
    limit: int | None = Query(default=None, ge=1, le=500),
) -> EnrichmentRunReport:
    """Enrich discovered jobs with full descriptions using human reading pauses."""
    try:
        report = await orchestrator.run_enrichment(limit=limit)
    except Exception as exc:
        err = f"Manual enrichment failed: {format_diagnostic_error(exc)}"
        _emit_route_log(orchestrator, "ERROR", "ENRICHER", err)
        raise HTTPException(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            detail=err,
        ) from exc
    if report.total_checked == 0:
        _emit_route_log(
            orchestrator,
            "INFO",
            "ENRICHER",
            "Manual enrichment skipped: 0 pending jobs need full descriptions.",
        )
    return report
