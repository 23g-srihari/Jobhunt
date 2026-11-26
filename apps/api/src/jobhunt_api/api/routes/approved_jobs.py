"""API endpoints for approved jobs, manual pipeline stages, and notes."""

from datetime import UTC, datetime
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from ...modules.collection.storage.approved_jobs import (
    VALID_PIPELINE_STAGES,
    ApprovedJobFilter,
)
from ...modules.collection.storage.repository import JobHuntRepository
from ..schemas.approved_jobs import (
    ApprovedJobDetailResponse,
    ApprovedJobsListResponse,
    JobAppliedUpdateRequest,
    JobAppliedUpdateResponse,
    JobNotesUpdateRequest,
    JobNotesUpdateResponse,
    JobStageUpdateRequest,
    JobStageUpdateResponse,
    row_to_approved_detail,
    row_to_approved_summary,
)
from .orchestrator import get_repository

router = APIRouter()
RepoDep = Annotated[JobHuntRepository, Depends(get_repository)]


@router.get("/approved-jobs", response_model=ApprovedJobsListResponse)
def list_approved_jobs(
    repo: RepoDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    min_score: int = Query(default=70, ge=0, le=100),
    is_applied: bool | None = Query(default=None),
    matched_slot: int | None = Query(default=None, ge=1, le=4),
    pipeline_stage: str | None = Query(default=None),
) -> ApprovedJobsListResponse:
    """List AI-approved jobs with optional score, slot, and stage filters."""
    normalized_stage: str | None = None
    if pipeline_stage is not None:
        normalized_stage = pipeline_stage.strip().upper()
        if normalized_stage not in VALID_PIPELINE_STAGES:
            raise HTTPException(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                detail=f"Invalid pipeline_stage: '{pipeline_stage}'.",
            )

    filters = ApprovedJobFilter(
        limit=limit,
        offset=offset,
        applied_only=is_applied,
        min_score=min_score,
        matched_slot=matched_slot,
        pipeline_stage=normalized_stage,
    )
    rows = repo.query_approved_jobs(filters)
    total_count = repo.count_filtered_approved_jobs(filters)
    return ApprovedJobsListResponse(
        total_count=total_count,
        jobs=[row_to_approved_summary(r) for r in rows],
    )


@router.get("/approved-jobs/{job_id}", response_model=ApprovedJobDetailResponse)
def get_approved_job_detail(
    job_id: str,
    repo: RepoDep,
) -> ApprovedJobDetailResponse:
    """Return full career intelligence and JD details for one approved job."""
    row = repo.get_approved_job(job_id)
    if not row:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND,
            detail=f"Approved job with ID '{job_id}' not found.",
        )
    return row_to_approved_detail(row)


@router.patch(
    "/approved-jobs/{job_id}/applied", response_model=JobAppliedUpdateResponse
)
def update_job_applied_status(
    job_id: str,
    update: JobAppliedUpdateRequest,
    repo: RepoDep,
) -> JobAppliedUpdateResponse:
    """Toggle applied status on an approved job."""
    row = repo.get_approved_job(job_id)
    if not row:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND,
            detail=f"Approved job with ID '{job_id}' not found.",
        )
    repo.toggle_job_applied(job_id, update.is_applied)
    updated = repo.get_approved_job(job_id) or {}
    applied_at_val = updated.get("applied_at")
    applied_at = (
        str(applied_at_val)
        if applied_at_val
        else (datetime.now(UTC).isoformat() if update.is_applied else None)
    )
    msg = "Marked as applied." if update.is_applied else "Reset to Tailored stage."
    return JobAppliedUpdateResponse(
        job_id=job_id,
        is_applied=update.is_applied,
        applied_at=applied_at,
        pipeline_stage=str(updated.get("pipeline_stage") or "TAILORED"),
        message=msg,
    )


@router.patch("/approved-jobs/{job_id}/stage", response_model=JobStageUpdateResponse)
def update_job_pipeline_stage(
    job_id: str,
    update: JobStageUpdateRequest,
    repo: RepoDep,
) -> JobStageUpdateResponse:
    """Update the manual 7-stage pipeline status for an approved job."""
    updated = repo.update_job_stage(job_id, update.stage)
    if not updated:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND,
            detail=f"Approved job with ID '{job_id}' not found.",
        )
    applied_at_val = updated.get("applied_at")
    return JobStageUpdateResponse(
        job_id=job_id,
        pipeline_stage=str(updated["pipeline_stage"]),
        is_applied=bool(updated.get("is_applied", 0)),
        applied_at=str(applied_at_val) if applied_at_val else None,
        message=f"Stage updated to {updated['pipeline_stage']}.",
    )


@router.patch("/approved-jobs/{job_id}/notes", response_model=JobNotesUpdateResponse)
def update_job_notes(
    job_id: str,
    update: JobNotesUpdateRequest,
    repo: RepoDep,
) -> JobNotesUpdateResponse:
    """Persist user preparation or application notes for an approved job."""
    if not repo.update_job_notes(job_id, update.notes):
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND,
            detail=f"Approved job with ID '{job_id}' not found.",
        )
    return JobNotesUpdateResponse(
        job_id=job_id,
        user_notes=update.notes,
        message="Notes saved.",
    )
