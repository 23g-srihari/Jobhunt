"""API routes for Hunt Logs sessions, activities, and storage hygiene."""

from datetime import date as calendar_date
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from ...modules.collection.observability import LogEvent, LogEventBroadcaster
from ...modules.collection.orchestrator import MasterCollectionOrchestrator
from ...modules.collection.orchestrator.validators import format_diagnostic_error
from ...modules.collection.storage.hunt_summary import (
    fetch_hunt_activities,
    fetch_hunt_sessions,
)
from ...modules.collection.storage.maintenance import (
    compact_and_purge_storage,
    fetch_storage_stats,
)
from ...modules.collection.storage.repository import JobHuntRepository
from .logs import get_broadcaster
from .orchestrator import get_orchestrator, get_repository

router = APIRouter(prefix="/api/hunt", tags=["hunt-logs"])

RepoDep = Annotated[JobHuntRepository, Depends(get_repository)]
OrchestratorDep = Annotated[MasterCollectionOrchestrator, Depends(get_orchestrator)]
BroadcasterDep = Annotated[LogEventBroadcaster, Depends(get_broadcaster)]


def _validate_iso_date(raw_date: str | None) -> str | None:
    """Validate optional YYYY-MM-DD date string or raise HTTP 422."""
    if raw_date is None:
        return None
    cleaned = raw_date.strip()
    try:
        calendar_date.fromisoformat(cleaned)
    except ValueError as exc:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail="Invalid date format. Expected YYYY-MM-DD.",
        ) from exc
    return cleaned


@router.get(
    "/sessions",
    response_model=dict[str, object],
    status_code=HTTPStatus.OK,
    summary="Retrieve daily hunt sessions with board breakdowns",
)
def list_hunt_sessions(
    repo: RepoDep,
    orchestrator: OrchestratorDep,
    limit: int = Query(default=30, ge=1, le=90),
) -> dict[str, object]:
    """Return persisted daily hunt sessions ordered newest first."""
    sessions = fetch_hunt_sessions(
        repo.db_path,
        is_scheduler_active=orchestrator.is_scheduler_active,
        limit=limit,
    )
    return {"sessions": sessions}


@router.get(
    "/activities",
    response_model=dict[str, object],
    status_code=HTTPStatus.OK,
    summary="Retrieve persisted agent activity logs from SQLite",
)
def list_hunt_activities(
    repo: RepoDep,
    limit: int = Query(default=100, ge=1, le=2000),
    date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
) -> dict[str, object]:
    """Return persisted activity logs ordered newest first."""
    validated_date = _validate_iso_date(date)
    activities = fetch_hunt_activities(
        repo.db_path,
        limit=limit,
        date_prefix=validated_date,
    )
    return {"activities": activities}


@router.get(
    "/storage/stats",
    response_model=dict[str, int],
    status_code=HTTPStatus.OK,
    summary="Retrieve local SQLite size and record counts",
)
def get_hunt_storage_stats(repo: RepoDep) -> dict[str, int]:
    """Return local database byte footprint and row counts."""
    return fetch_storage_stats(repo.db_path, retention_days=20)


@router.post(
    "/maintenance/purge",
    response_model=dict[str, int],
    status_code=HTTPStatus.OK,
    summary="Purge expired SQLite records and compact database file",
)
def purge_and_compact_hunt_storage(
    repo: RepoDep,
    orchestrator: OrchestratorDep,
    broadcaster: BroadcasterDep,
    retention_days: int = Query(default=20, ge=1, le=90),
) -> dict[str, int]:
    """Delete rows older than retention_days and run SQLite VACUUM."""
    if orchestrator.is_running:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail="Cannot purge and compact SQLite while a hunt sweep is running.",
        )
    try:
        result = compact_and_purge_storage(repo.db_path, retention_days=retention_days)
    except Exception as exc:
        err_msg = f"SQLite purge & compaction failed: {format_diagnostic_error(exc)}"
        repo.save_log(level="ERROR", source="STORAGE", message=err_msg)
        broadcaster.publish(LogEvent(level="ERROR", source="STORAGE", message=err_msg))
        raise HTTPException(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            detail=err_msg,
        ) from exc

    if result["purged_jobs"] > 0 or result["purged_logs"] > 0:
        msg = (
            f"Purged {result['purged_jobs']} jobs and {result['purged_logs']} "
            f"logs older than {retention_days} days and compacted SQLite."
        )
    else:
        msg = (
            f"SQLite compacted cleanly (0 records older than {retention_days} days; "
            f"{result['db_size_bytes_after']} bytes)."
        )
    repo.save_log(level="INFO", source="STORAGE", message=msg)
    broadcaster.publish(LogEvent(level="INFO", source="STORAGE", message=msg))
    return result
