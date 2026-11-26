"""API endpoints for local markdown resume management."""

import contextlib
from http import HTTPStatus
from typing import Annotated, cast

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

from ...modules.collection.observability import LogEvent
from ...modules.resumes import (
    ResumeDetail,
    ResumeListResponse,
    ResumeStorageManager,
    ResumeUploadRequest,
)

router = APIRouter(prefix="/api/resumes", tags=["resumes"])


def get_resume_manager(request: Request) -> ResumeStorageManager:
    """Extract resume manager from FastAPI application state."""
    return cast(ResumeStorageManager, request.app.state.resume_manager)


ManagerDep = Annotated[ResumeStorageManager, Depends(get_resume_manager)]


def _emit_resume_warning(request: Request, message: str) -> None:
    broadcaster = getattr(request.app.state, "log_broadcaster", None)
    repo = getattr(request.app.state, "repository", None)
    if broadcaster is not None:
        with contextlib.suppress(Exception):
            broadcaster.publish(
                LogEvent(level="WARNING", source="RESUME_MANAGER", message=message)
            )
    if repo is not None:
        with contextlib.suppress(Exception):
            repo.save_log(level="WARNING", source="RESUME_MANAGER", message=message)


@router.get(
    "",
    response_model=ResumeListResponse,
    status_code=HTTPStatus.OK,
    summary="List all configured resume slots (1-4)",
)
def list_resumes(manager: ManagerDep) -> ResumeListResponse:
    """Return all assigned resume slots and start readiness status."""
    return manager.list_resumes()


@router.get(
    "/{slot}",
    response_model=ResumeDetail,
    status_code=HTTPStatus.OK,
    summary="Get full markdown content of a resume slot",
)
def get_resume_detail(slot: int, manager: ManagerDep) -> ResumeDetail:
    """Fetch raw markdown and metadata for a specific resume slot."""
    if slot < 1 or slot > 4:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=f"Slot must be between 1 and 4, got {slot}.",
        )
    resume = manager.get_resume(slot)
    if resume is None:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND,
            detail=f"No resume configured in slot {slot}.",
        )
    return resume


@router.post(
    "/{slot}",
    response_model=ResumeDetail,
    status_code=HTTPStatus.OK,
    summary="Upload or update a resume in a specific slot via JSON",
)
def upload_resume_json(
    slot: int,
    payload: ResumeUploadRequest,
    manager: ManagerDep,
) -> ResumeDetail:
    """Save or replace a markdown resume file on disk and in database via JSON."""
    if slot < 1 or slot > 4:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=f"Slot must be between 1 and 4, got {slot}.",
        )
    return manager.save_resume(
        slot=slot,
        custom_name=payload.custom_name,
        raw_markdown=payload.raw_markdown,
        years_of_experience=payload.years_of_experience,
    )


@router.post(
    "/{slot}/upload",
    response_model=ResumeDetail,
    status_code=HTTPStatus.OK,
    summary="Upload a .md file directly via multipart form data",
)
async def upload_resume_file(
    request: Request,
    slot: int,
    manager: ManagerDep,
    custom_name: Annotated[str, Form(description="Label for this resume")],
    file: Annotated[UploadFile, File(description="Markdown (.md) resume file")],
    years_of_experience: Annotated[
        float, Form(description="Years of experience for this profile (0.0 - 50.0)")
    ] = 0.0,
) -> ResumeDetail:
    """Accept strictly .md file upload, validate extension, and save."""
    if slot < 1 or slot > 4:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=f"Slot must be between 1 and 4, got {slot}.",
        )

    if years_of_experience < 0.0 or years_of_experience > 50.0:
        msg = (
            f"years_of_experience must be between 0.0 and 50.0, "
            f"got {years_of_experience}."
        )
        _emit_resume_warning(request, f"Slot {slot} upload rejected: {msg}")
        raise HTTPException(status_code=HTTPStatus.UNPROCESSABLE_ENTITY, detail=msg)

    filename = file.filename or ""
    if not filename.lower().endswith(".md"):
        msg = (
            f"Invalid file type '{filename}'. Strictly only Markdown (.md) "
            "files are accepted."
        )
        _emit_resume_warning(request, f"Slot {slot} upload rejected: {msg}")
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail=msg)

    clean_name = custom_name.strip()
    if not clean_name:
        msg = "custom_name cannot be blank."
        _emit_resume_warning(request, f"Slot {slot} upload rejected: {msg}")
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail=msg)

    content_bytes = await file.read()
    try:
        raw_markdown = content_bytes.decode("utf-8")
    except UnicodeDecodeError as err:
        msg = "File content must be valid UTF-8 encoded text."
        _emit_resume_warning(request, f"Slot {slot} upload rejected: {msg}")
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail=msg) from err

    if len(raw_markdown.strip()) < 10:
        msg = "Resume content must contain at least 10 non-whitespace characters."
        _emit_resume_warning(request, f"Slot {slot} upload rejected: {msg}")
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail=msg)

    return manager.save_resume(
        slot=slot,
        custom_name=clean_name,
        raw_markdown=raw_markdown,
        years_of_experience=years_of_experience,
    )


@router.delete(
    "/{slot}",
    status_code=HTTPStatus.NO_CONTENT,
    summary="Delete a resume from a specific slot",
)
def delete_resume(slot: int, manager: ManagerDep) -> None:
    """Permanently delete a resume from database and disk."""
    if slot < 1 or slot > 4:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=f"Slot must be between 1 and 4, got {slot}.",
        )
    deleted = manager.delete_resume(slot)
    if not deleted:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND,
            detail=f"No resume found in slot {slot} to delete.",
        )
