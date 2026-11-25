"""API routes for candidate profile retrieval and updates."""

from http import HTTPStatus
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request

from ...modules.candidate import (
    CandidateProfile,
    CandidateProfileService,
    CandidateProfileUpdate,
)

router = APIRouter(prefix="/api/candidate-profile", tags=["candidate-profile"])


def get_candidate_service(request: Request) -> CandidateProfileService:
    """Extract candidate service from application state."""
    return cast(CandidateProfileService, request.app.state.candidate_profile_service)


ServiceDep = Annotated[CandidateProfileService, Depends(get_candidate_service)]


@router.get(
    "",
    response_model=CandidateProfile,
    status_code=HTTPStatus.OK,
    summary="Get candidate profile",
)
def get_candidate_profile(service: ServiceDep) -> CandidateProfile:
    """Retrieve the candidate profile or empty default if unset."""
    return service.get_profile()


@router.put(
    "",
    response_model=CandidateProfile,
    status_code=HTTPStatus.OK,
    summary="Update candidate profile",
)
def update_candidate_profile(
    payload: CandidateProfileUpdate, service: ServiceDep
) -> CandidateProfile:
    """Persist candidate profile details to local SQLite."""
    return service.save_profile(payload)
