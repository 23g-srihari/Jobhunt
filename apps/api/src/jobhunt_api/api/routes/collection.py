"""Job collection endpoint — triggers live scraping for a search profile."""

from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ...modules.collection.adapters.jobspy.indeed.collector import IndeedJobCollector
from ...modules.collection.adapters.jobspy.linkedin.collector import (
    LinkedInJobCollector,
)
from ...modules.collection.adapters.jobspy.naukri.collector import NaukriJobCollector
from ...modules.collection.contracts import DiscoveredJobPosting, SearchProfile
from ...modules.collection.search_profile.collection_service import (
    ProfileCollectionService,
)
from ...modules.collection.search_profile.service import SearchProfileService
from .search_profiles import get_service

router = APIRouter(prefix="/api/collect", tags=["collection"])

ServiceDep = Annotated[SearchProfileService, Depends(get_service)]


def _build_collection_service() -> ProfileCollectionService:
    return ProfileCollectionService(
        collectors=[
            LinkedInJobCollector(),
            IndeedJobCollector(),
            NaukriJobCollector(),
        ]
    )


class SourceSummary(BaseModel):
    keyword_group: str
    source: str
    status: str
    found: int
    elapsed_seconds: float
    errors: list[str]


class CollectionResponse(BaseModel):
    profile_id: str
    profile_name: str
    total_raw: int
    duplicate_count: int
    unique_jobs_found: int
    source_summaries: list[SourceSummary]
    jobs: list[DiscoveredJobPosting]

    model_config = {"arbitrary_types_allowed": True}


@router.post(
    "/{profile_id}",
    response_model=CollectionResponse,
    status_code=HTTPStatus.OK,
    summary="Collect jobs for a search profile",
)
def collect_jobs_for_profile(
    profile_id: UUID,
    service: ServiceDep,
    hours_old: int = 336,
    results_wanted: int = 20,
    fetch_descriptions: bool = False,
) -> CollectionResponse:
    """Run live job collection for a saved search profile.

    - **hours_old**: How far back to look (default 336 = 14 days)
    - **results_wanted**: Max results per keyword group per source (default 20)
    - **fetch_descriptions**: Fetch full job descriptions (slower, default false)
    """
    try:
        profile_response = service.get_profile(profile_id)
    except KeyError as error:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, detail=str(error)
        ) from error

    profile = SearchProfile(
        profile_id=profile_response.profile_id,
        name=profile_response.name,
        keywords_list=profile_response.keywords_list,
        location=profile_response.location,
        country_code=profile_response.country_code,
        active=profile_response.active,
        created_at=profile_response.created_at,
        updated_at=profile_response.updated_at,
    )

    collection_service = _build_collection_service()
    result = collection_service.collect(
        profile,
        hours_old=hours_old,
        results_wanted=results_wanted,
        fetch_descriptions=fetch_descriptions,
    )

    return CollectionResponse(
        profile_id=str(profile_id),
        profile_name=profile_response.name,
        total_raw=result.total_raw,
        duplicate_count=result.duplicate_count,
        unique_jobs_found=len(result.jobs),
        source_summaries=[
            SourceSummary(
                keyword_group=s.keyword_group,
                source=s.source,
                status=s.status,
                found=s.found,
                elapsed_seconds=s.elapsed_seconds,
                errors=list(s.errors),
            )
            for s in result.source_summaries
        ],
        jobs=list(result.jobs),
    )
