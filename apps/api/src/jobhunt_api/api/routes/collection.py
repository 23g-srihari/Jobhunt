"""Plan and run collection for the saved search profiles."""

from http import HTTPStatus
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from ...config import settings
from ...modules.collection.job_source import JobSource
from ...modules.collection.planning import (
    CollectionPlan,
    CollectionPlanner,
    CollectionStateStore,
    PlannedCollectionService,
)
from ...modules.collection.search_profile.service import SearchProfileService
from ..schemas.collection import (
    CollectionPlanResponse,
    CollectionResponse,
    plan_response,
    to_search_profile,
    unit_summary,
)
from .search_profiles import get_service

router = APIRouter(prefix="/api/collect", tags=["collection"])

ServiceDep = Annotated[SearchProfileService, Depends(get_service)]


def get_state_store(request: Request) -> CollectionStateStore:
    return cast(CollectionStateStore, request.app.state.collection_state_store)


def get_collectors(request: Request) -> tuple[JobSource, ...]:
    return cast(tuple[JobSource, ...], request.app.state.collectors)


StateStoreDep = Annotated[CollectionStateStore, Depends(get_state_store)]
CollectorsDep = Annotated[tuple[JobSource, ...], Depends(get_collectors)]


@router.post(
    "/plan",
    response_model=CollectionPlanResponse,
    status_code=HTTPStatus.OK,
    summary="Preview the collection plan without scraping",
)
def preview_collection_plan(
    service: ServiceDep,
    state_store: StateStoreDep,
) -> CollectionPlanResponse:
    """Preview which keyword groups will be collected and their lookback windows."""
    all_profiles = tuple(
        to_search_profile(response)
        for response in service.list_profiles(active_only=False)
    )
    planner = CollectionPlanner(state_store)
    planner.synchronize_retirements(all_profiles)
    plan: CollectionPlan = planner.plan(all_profiles)
    return plan_response(plan, state_store)


@router.post(
    "/{profile_id}",
    response_model=CollectionResponse,
    status_code=HTTPStatus.OK,
    summary="Collect jobs for a search profile",
)
def collect_jobs_for_profile(
    profile_id: UUID,
    service: ServiceDep,
    state_store: StateStoreDep,
    collectors: CollectorsDep,
    results_wanted: int = settings.default_results_per_search,
    fetch_descriptions: bool = False,
) -> CollectionResponse:
    """Plan and run collection for the keyword groups of one active profile."""
    try:
        profile_response = service.get_profile(profile_id)
    except KeyError as error:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, detail=str(error)
        ) from error

    profile = to_search_profile(profile_response)
    if not profile.active:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail="Profile is inactive; activate it before collecting.",
        )

    all_profiles = tuple(
        to_search_profile(response)
        for response in service.list_profiles(active_only=False)
    )
    planner = CollectionPlanner(state_store)
    planner.synchronize_retirements(all_profiles)
    plan = planner.plan((profile,))
    executor = PlannedCollectionService(
        collectors=collectors,
        state_store=state_store,
    )
    result = executor.execute(
        plan,
        results_wanted=results_wanted,
        fetch_descriptions=fetch_descriptions,
    )

    units = [unit_summary(outcome, state_store) for outcome in result.unit_outcomes]
    return CollectionResponse(
        profile_id=str(profile_id),
        profile_name=profile_response.name,
        total_raw=result.total_raw,
        duplicate_count=result.duplicate_count,
        unique_jobs_found=len(result.jobs),
        units=units,
        source_summaries=[
            summary for unit in units for summary in unit.source_summaries
        ],
        jobs=list(result.jobs),
    )
