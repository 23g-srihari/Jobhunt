"""REST API endpoints for search profile management."""

from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from ...modules.collection.contracts import (
    SearchProfile,
    SearchProfileResponse,
)
from ...modules.collection.search_profile.service import SearchProfileService

router = APIRouter(prefix="/api/search-profiles", tags=["search-profiles"])


def get_service() -> SearchProfileService:
    """Dependency: returns the shared service instance."""
    return _shared_service


_shared_service = SearchProfileService()

ServiceDep = Annotated[SearchProfileService, Depends(get_service)]


@router.post(
    "",
    response_model=SearchProfileResponse,
    status_code=HTTPStatus.CREATED,
    summary="Create a search profile",
)
def create_search_profile(
    profile: SearchProfile, service: ServiceDep
) -> SearchProfileResponse:
    """Create a new job search profile with keywords and location preferences.

    - **name**: Friendly label, e.g. "Backend Python Bengaluru"
    - **keywords_list**: One or more groups; each group is comma-separated AND terms.
      e.g. `[{"keywords": "Python, Backend"}, {"keywords": "Django, FastAPI"}]`
    - **location**: Job location, e.g. "Bengaluru"
    - **country_code**: Defaults to "india"
    - **active**: Defaults to true
    """
    try:
        return service.create_profile(profile)
    except ValueError as error:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT, detail=str(error)
        ) from error


@router.get(
    "",
    response_model=list[SearchProfileResponse],
    summary="List search profiles",
)
def list_search_profiles(
    service: ServiceDep, active_only: bool = True
) -> list[SearchProfileResponse]:
    """List all search profiles. Pass `active_only=false` to include inactive ones."""
    return list(service.list_profiles(active_only=active_only))


@router.get(
    "/{profile_id}",
    response_model=SearchProfileResponse,
    summary="Get a search profile by ID",
)
def get_search_profile(profile_id: UUID, service: ServiceDep) -> SearchProfileResponse:
    """Retrieve a single search profile by its UUID."""
    try:
        return service.get_profile(profile_id)
    except KeyError as error:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, detail=str(error)
        ) from error


@router.put(
    "/{profile_id}",
    response_model=SearchProfileResponse,
    summary="Update a search profile",
)
def update_search_profile(
    profile_id: UUID, updated_profile: SearchProfile, service: ServiceDep
) -> SearchProfileResponse:
    """Replace an existing search profile with new values."""
    try:
        return service.update_profile(profile_id, updated_profile)
    except KeyError as error:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, detail=str(error)
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=HTTPStatus.BAD_REQUEST, detail=str(error)
        ) from error


@router.delete(
    "/{profile_id}",
    status_code=HTTPStatus.NO_CONTENT,
    summary="Delete a search profile",
)
def delete_search_profile(profile_id: UUID, service: ServiceDep) -> None:
    """Delete a search profile by its UUID."""
    try:
        service.delete_profile(profile_id)
    except KeyError as error:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, detail=str(error)
        ) from error
