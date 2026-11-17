"""API endpoints for local markdown resume management."""

from http import HTTPStatus
from typing import Annotated, cast

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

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
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=(
                "years_of_experience must be between 0.0 and 50.0, "
                f"got {years_of_experience}."
            ),
        )

    # 1. Enforce strict .md extension
    filename = file.filename or ""
    if not filename.lower().endswith(".md"):
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST,
            detail=(
                f"Invalid file type '{filename}'. Strictly only Markdown (.md) "
                "files are accepted."
            ),
        )

    # 2. Validate custom name
    clean_name = custom_name.strip()
    if not clean_name:
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST,
            detail="custom_name cannot be blank.",
        )

    # 3. Read and decode content safely
    content_bytes = await file.read()
    try:
        raw_markdown = content_bytes.decode("utf-8")
    except UnicodeDecodeError as err:
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST,
            detail="File content must be valid UTF-8 encoded text.",
        ) from err

    if len(raw_markdown.strip()) < 10:
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST,
            detail="Resume content must contain at least 10 non-whitespace characters.",
        )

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
