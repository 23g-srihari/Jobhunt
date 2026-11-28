"""Plan and run collection for the saved search profiles."""

import contextlib
from http import HTTPStatus
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from ...config import settings
from ...modules.collection.adapters.jobspy import (
    JobSpyPatchManager,
    PatchUpgradeResult,
    PatchUpgradeStatus,
    check_jobspy_update,
)
from ...modules.collection.contracts import JobSourceName
from ...modules.collection.job_source import JobSource
from ...modules.collection.observability import LogEvent
from ...modules.collection.orchestrator.notifier import (
    clear_code_red,
    collect_quarantined_sources,
    push_notification,
)
from ...modules.collection.planning import (
    CollectionPlan,
    CollectionPlanner,
    CollectionStateStore,
    PlannedCollectionService,
)
from ...modules.collection.profiles.service import SearchProfileService
from ...modules.collection.storage import NotificationInput
from ..schemas.collection import (
    CollectionPlanResponse,
    CollectionResponse,
    JobSpyUpdateCheckResponse,
    PatchUpgradeRequest,
    PatchUpgradeResponse,
    SourceQuarantineView,
    SourcesQuarantineStatusResponse,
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


def _emit_collector_log(request: Request, level: str, message: str) -> None:
    broadcaster = getattr(request.app.state, "log_broadcaster", None)
    repo = getattr(request.app.state, "repository", None)
    if broadcaster is not None:
        with contextlib.suppress(Exception):
            broadcaster.publish(
                LogEvent(level=level, source="COLLECTOR", message=message)
            )
    if repo is not None:
        with contextlib.suppress(Exception):
            repo.save_log(level=level, source="COLLECTOR", message=message)


def _emit_patch_notification(request: Request, result: PatchUpgradeResult) -> None:
    repo = getattr(request.app.state, "repository", None)
    broadcaster = getattr(request.app.state, "log_broadcaster", None)
    state_store = getattr(request.app.state, "collection_state_store", None)
    if result.status == PatchUpgradeStatus.PATCH_VERIFIED:
        push_notification(
            repo,
            broadcaster,
            NotificationInput(
                title="JobSpy Engine Verified",
                message=result.message,
                notif_type="sync",
                action_route="/settings",
            ),
        )
        if state_store is not None and not collect_quarantined_sources(
            state_store.list_states()
        ):
            clear_code_red(repo, broadcaster)
    elif result.status in (
        PatchUpgradeStatus.PATCH_PROBE_FAILED,
        PatchUpgradeStatus.UPGRADE_FAILED,
    ):
        push_notification(
            repo,
            broadcaster,
            NotificationInput(
                title="JobSpy Patch Warning",
                message=result.message,
                notif_type="warning",
                action_route="/settings",
            ),
        )


def _patch_result_log_level(status: PatchUpgradeStatus) -> str:
    healthy = (
        PatchUpgradeStatus.PATCH_VERIFIED,
        PatchUpgradeStatus.NO_PATCH_AVAILABLE,
    )
    return "INFO" if status in healthy else "WARNING"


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
        to_search_profile(r) for r in service.list_profiles(active_only=False)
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
        to_search_profile(r) for r in service.list_profiles(active_only=False)
    )
    planner = CollectionPlanner(state_store)
    planner.synchronize_retirements(all_profiles)
    plan = planner.plan((profile,))
    executor = PlannedCollectionService(collectors=collectors, state_store=state_store)
    result = executor.execute(
        plan, results_wanted=results_wanted, fetch_descriptions=fetch_descriptions
    )

    units = [unit_summary(outcome, state_store) for outcome in result.unit_outcomes]
    return CollectionResponse(
        profile_id=str(profile_id),
        profile_name=profile_response.name,
        total_raw=result.total_raw,
        duplicate_count=result.duplicate_count,
        unique_jobs_found=len(result.jobs),
        units=units,
        source_summaries=[s for u in units for s in u.source_summaries],
        jobs=list(result.jobs),
    )


@router.get(
    "/sources/status",
    response_model=SourcesQuarantineStatusResponse,
    status_code=HTTPStatus.OK,
    summary="Get quarantine and health status for all job sources",
)
def get_sources_status(
    state_store: StateStoreDep,
    collectors: CollectorsDep,
) -> SourcesQuarantineStatusResponse:
    """Return health posture and library version for each job source."""
    manager = JobSpyPatchManager(state_store=state_store, collectors=collectors)
    statuses = manager.get_sources_status()
    version = manager.get_installed_version()
    return SourcesQuarantineStatusResponse(
        sources=[
            SourceQuarantineView(
                source=status.source.value,
                is_quarantined=status.is_quarantined,
                reason=status.reason,
                failures=status.failures,
            )
            for status in statuses
        ],
        jobspy_version=version,
    )


@router.post(
    "/sources/check-update",
    response_model=JobSpyUpdateCheckResponse,
    status_code=HTTPStatus.OK,
    summary="Check PyPI for newer python-jobspy releases without installing",
)
def check_sources_update(request: Request) -> JobSpyUpdateCheckResponse:
    """Perform a read-only PyPI lookup and emit a deduplicated update notice."""
    checker = getattr(request.app.state, "jobspy_update_checker", None)
    check_result = checker() if callable(checker) else check_jobspy_update()
    notified = False
    if check_result.update_available and check_result.latest_version:
        repo = getattr(request.app.state, "repository", None)
        broadcaster = getattr(request.app.state, "log_broadcaster", None)
        latest = check_result.latest_version
        installed = check_result.installed_version
        notified = push_notification(
            repo,
            broadcaster,
            NotificationInput(
                title="JobSpy Patch Available",
                message=(
                    f"python-jobspy v{latest} is available on PyPI "
                    f"(installed v{installed}). Update in Settings."
                ),
                notif_type="sync",
                action_route="/settings",
                dedupe_key=f"jobspy-patch-{latest}",
            ),
        )
    return JobSpyUpdateCheckResponse(
        installed_version=check_result.installed_version,
        latest_version=check_result.latest_version,
        update_available=check_result.update_available,
        checked=check_result.checked,
        notified=notified,
        message=check_result.message,
    )


@router.post(
    "/sources/upgrade-and-verify",
    response_model=PatchUpgradeResponse,
    status_code=HTTPStatus.OK,
    summary="Upgrade python-jobspy and verify sources with probe",
)
def upgrade_and_verify_sources(
    request: Request,
    state_store: StateStoreDep,
    collectors: CollectorsDep,
    body: PatchUpgradeRequest | None = None,
) -> PatchUpgradeResponse:
    """Upgrade python-jobspy, compare versions, and un-quarantine on probe pass."""
    request_data = body or PatchUpgradeRequest()
    target_source: JobSourceName | None = None
    if request_data.source:
        try:
            target_source = JobSourceName(request_data.source.lower())
        except ValueError as err:
            msg = f"Unknown source '{request_data.source}'."
            _emit_collector_log(request, "WARNING", f"Patch verify rejected: {msg}")
            raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail=msg) from err

    manager = JobSpyPatchManager(state_store=state_store, collectors=collectors)
    result = manager.upgrade_and_verify(
        source=target_source, force_probe=request_data.force_probe
    )
    lvl = _patch_result_log_level(result.status)
    _emit_collector_log(
        request,
        lvl,
        f"JobSpy patch/probe [{result.status.value}] "
        f"(v{result.previous_version} -> v{result.current_version}): {result.message}",
    )
    _emit_patch_notification(request, result)
    return PatchUpgradeResponse(
        status=result.status.value,
        previous_version=result.previous_version,
        current_version=result.current_version,
        source=result.source.value if result.source else None,
        quarantine_cleared=result.quarantine_cleared,
        units_unquarantined=result.units_unquarantined,
        message=result.message,
    )


@router.post(
    "/sources/{source_name}/upgrade-and-verify",
    response_model=PatchUpgradeResponse,
    status_code=HTTPStatus.OK,
    summary="Upgrade python-jobspy and verify a specific source",
)
def upgrade_and_verify_specific_source(
    request: Request,
    source_name: str,
    state_store: StateStoreDep,
    collectors: CollectorsDep,
    force_probe: bool = False,
) -> PatchUpgradeResponse:
    """Upgrade python-jobspy and probe one source to restore it."""
    try:
        source = JobSourceName(source_name.lower())
    except ValueError as err:
        msg = f"Unknown source '{source_name}'."
        _emit_collector_log(request, "WARNING", f"Patch verify rejected: {msg}")
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST, detail=msg) from err

    manager = JobSpyPatchManager(state_store=state_store, collectors=collectors)
    result = manager.upgrade_and_verify(source=source, force_probe=force_probe)
    lvl = _patch_result_log_level(result.status)
    _emit_collector_log(
        request,
        lvl,
        f"JobSpy patch/probe for {source.value} "
        f"[{result.status.value}]: {result.message}",
    )
    _emit_patch_notification(request, result)
    return PatchUpgradeResponse(
        status=result.status.value,
        previous_version=result.previous_version,
        current_version=result.current_version,
        source=result.source.value if result.source else None,
        quarantine_cleared=result.quarantine_cleared,
        units_unquarantined=result.units_unquarantined,
        message=result.message,
    )
