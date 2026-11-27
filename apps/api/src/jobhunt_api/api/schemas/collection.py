"""Transport representation of the collection plan and the collection result."""

from datetime import datetime

from pydantic import BaseModel

from ...modules.collection.contracts import DiscoveredJobPosting, SearchProfile
from ...modules.collection.contracts.search_profile import SearchProfileResponse
from ...modules.collection.planning import (
    CollectionPlan,
    CollectionStateStore,
    PlannedUnit,
    PlannedUnitOutcome,
    SearchUnitState,
    SourceRunSummary,
)


class SourceSummary(BaseModel):
    """Per-source outcome of one planned unit."""

    keyword_group: str
    source: str
    status: str
    found: int
    elapsed_seconds: float
    errors: list[str]


class PlannedUnitView(BaseModel):
    """One planned unit as shown before any collection runs."""

    unit_id: str
    search_term: str
    location: str
    country_code: str
    mode: str
    hours_old: int
    hours_old_by_source: dict[str, int]
    sources_to_collect: list[str]
    bootstrapped_at: datetime | None
    last_collected_at: datetime | None
    consecutive_failures: int


class UnitSummary(BaseModel):
    """One collected unit with its source outcomes and stored progress."""

    unit_id: str
    search_term: str
    location: str
    country_code: str
    mode: str
    hours_old: int
    hours_old_by_source: dict[str, int]
    status: str
    completed_sources: list[str]
    failed_sources: list[str]
    total_raw: int
    duplicate_count: int
    bootstrapped_at: datetime | None
    last_collected_at: datetime | None
    consecutive_failures: int
    source_summaries: list[SourceSummary]


class CollectionPlanResponse(BaseModel):
    """The work list the planner produced for the current cycle."""

    planned_at: datetime
    units: list[PlannedUnitView]


class CollectionResponse(BaseModel):
    """The result of one collection cycle for one profile."""

    profile_id: str
    profile_name: str
    total_raw: int
    duplicate_count: int
    unique_jobs_found: int
    units: list[UnitSummary]
    source_summaries: list[SourceSummary]
    jobs: list[DiscoveredJobPosting]

    model_config = {"arbitrary_types_allowed": True}


class SourceQuarantineView(BaseModel):
    """Quarantine status of one job source for API display."""

    source: str
    is_quarantined: bool
    reason: str | None = None
    failures: int = 0


class SourcesQuarantineStatusResponse(BaseModel):
    """Aggregate sources status and installed JobSpy version."""

    sources: list[SourceQuarantineView]
    jobspy_version: str


class JobSpyUpdateCheckResponse(BaseModel):
    """Result of checking PyPI for a newer python-jobspy release."""

    installed_version: str
    latest_version: str | None = None
    update_available: bool
    checked: bool
    notified: bool
    message: str


class PatchUpgradeRequest(BaseModel):
    """Optional source and force flag for library upgrade and verification."""

    source: str | None = None
    force_probe: bool = False


class PatchUpgradeResponse(BaseModel):
    """Outcome of JobSpy upgrade and probe attempt."""

    status: str
    previous_version: str
    current_version: str
    source: str | None = None
    quarantine_cleared: bool
    units_unquarantined: int
    message: str


def to_search_profile(response: SearchProfileResponse) -> SearchProfile:
    """Rebuild the domain profile from its stored response."""
    return SearchProfile(
        profile_id=response.profile_id,
        name=response.name,
        keywords_list=response.keywords_list,
        location=response.location,
        country_code=response.country_code,
        active=response.active,
        created_at=response.created_at,
        updated_at=response.updated_at,
    )


def planned_unit_view(
    planned_unit: PlannedUnit,
    state_store: CollectionStateStore,
) -> PlannedUnitView:
    bootstrapped_at, last_collected_at, consecutive_failures = _stored_progress(
        state_store.get_state(planned_unit.unit.unit_id)
    )
    return PlannedUnitView(
        unit_id=planned_unit.unit.unit_id,
        search_term=planned_unit.unit.search_term,
        location=planned_unit.unit.location,
        country_code=planned_unit.unit.country_code,
        mode=planned_unit.mode.value,
        hours_old=planned_unit.hours_old,
        hours_old_by_source={
            source.value: hours
            for source, hours in sorted(planned_unit.hours_old_by_source.items())
        },
        sources_to_collect=sorted(
            source.value for source in planned_unit.sources_to_collect
        ),
        bootstrapped_at=bootstrapped_at,
        last_collected_at=last_collected_at,
        consecutive_failures=consecutive_failures,
    )


def unit_summary(
    outcome: PlannedUnitOutcome,
    state_store: CollectionStateStore,
) -> UnitSummary:
    bootstrapped_at, last_collected_at, consecutive_failures = _stored_progress(
        state_store.get_state(outcome.unit.unit_id)
    )
    return UnitSummary(
        unit_id=outcome.unit.unit_id,
        search_term=outcome.unit.search_term,
        location=outcome.unit.location,
        country_code=outcome.unit.country_code,
        mode=outcome.mode.value,
        hours_old=outcome.hours_old,
        hours_old_by_source={
            source.value: hours
            for source, hours in sorted(outcome.hours_old_by_source.items())
        },
        status=outcome.status.value,
        completed_sources=sorted(source.value for source in outcome.completed_sources),
        failed_sources=sorted(source.value for source in outcome.failed_sources),
        total_raw=outcome.total_raw,
        duplicate_count=outcome.duplicate_count,
        bootstrapped_at=bootstrapped_at,
        last_collected_at=last_collected_at,
        consecutive_failures=consecutive_failures,
        source_summaries=[
            _source_summary(summary) for summary in outcome.source_summaries
        ],
    )


def plan_response(
    plan: CollectionPlan,
    state_store: CollectionStateStore,
) -> CollectionPlanResponse:
    return CollectionPlanResponse(
        planned_at=plan.planned_at,
        units=[
            planned_unit_view(planned_unit, state_store) for planned_unit in plan.units
        ],
    )


def _source_summary(summary: SourceRunSummary) -> SourceSummary:
    return SourceSummary(
        keyword_group=summary.keyword_group,
        source=summary.source,
        status=summary.status,
        found=summary.found,
        elapsed_seconds=summary.elapsed_seconds,
        errors=list(summary.errors),
    )


def _stored_progress(
    state: SearchUnitState | None,
) -> tuple[datetime | None, datetime | None, int]:
    if state is None:
        return None, None, 0
    return state.bootstrapped_at, state.last_collected_at, state.consecutive_failures
