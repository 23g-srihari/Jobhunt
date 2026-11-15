"""Pure transitions of the per-unit collection progress record."""

from datetime import UTC, datetime

from ...contracts.sources import JobSourceName
from ..models import SearchUnitState

DEFAULT_PARSER_FAILURE_THRESHOLD = 3
DEFAULT_QUARANTINE_REASON = "JobSpy HTML selector broken - Requires library patch"


def mark_unit_started(
    state: SearchUnitState | None,
    *,
    unit_id: str,
    run_id: str,
) -> SearchUnitState:
    """Record that scraping has begun for this unit in a specific run."""
    return SearchUnitState(
        unit_id=unit_id,
        bootstrapped_at=state.bootstrapped_at if state else None,
        last_collected_at=state.last_collected_at if state else None,
        consecutive_failures=state.consecutive_failures if state else 0,
        completed_sources=state.completed_sources if state else frozenset(),
        pending_sources=state.pending_sources if state else frozenset(),
        last_success_by_source=dict(state.last_success_by_source) if state else {},
        source_failures=dict(state.source_failures) if state else {},
        quarantined_sources=dict(state.quarantined_sources) if state else {},
        active_run_id=run_id,
    )


def record_unit_success(
    state: SearchUnitState | None,
    *,
    unit_id: str,
    completed_sources: frozenset[JobSourceName],
    failed_sources: frozenset[JobSourceName],
    completed_at: datetime,
) -> SearchUnitState:
    """Record source outcomes, keeping failed sources pending for retry."""
    normalized_completed_at = _as_utc(completed_at)
    previously_completed = state.completed_sources if state else frozenset()
    previously_pending = state.pending_sources if state else frozenset()
    merged_completed = previously_completed | completed_sources
    merged_pending = (previously_pending | failed_sources) - completed_sources
    previously_successful = dict(state.last_success_by_source) if state else {}
    previously_successful.update(
        (source, normalized_completed_at) for source in completed_sources
    )

    failures = dict(state.source_failures) if state else {}
    quarantined = dict(state.quarantined_sources) if state else {}
    for source in completed_sources:
        failures[source] = 0
        quarantined.pop(source, None)

    for source in failed_sources:
        current_fails = failures.get(source, 0) + 1
        failures[source] = current_fails
        if current_fails >= DEFAULT_PARSER_FAILURE_THRESHOLD:
            quarantined[source] = DEFAULT_QUARANTINE_REASON

    return SearchUnitState(
        unit_id=unit_id,
        bootstrapped_at=(
            state.bootstrapped_at if state and state.bootstrapped_at else None
        ),
        last_collected_at=normalized_completed_at,
        consecutive_failures=0,
        completed_sources=merged_completed,
        pending_sources=merged_pending,
        last_success_by_source=previously_successful,
        source_failures=failures,
        quarantined_sources=quarantined,
        active_run_id=None,
    )


def record_unit_failure(
    state: SearchUnitState | None,
    *,
    unit_id: str,
    failed_sources: frozenset[JobSourceName] | None = None,
) -> SearchUnitState:
    """Record a collection run in which no source completed."""
    previous_failures = state.consecutive_failures if state else 0
    failures = dict(state.source_failures) if state else {}
    quarantined = dict(state.quarantined_sources) if state else {}

    target_sources = (
        frozenset(JobSourceName) if failed_sources is None else failed_sources
    )
    for source in target_sources:
        current_fails = failures.get(source, 0) + 1
        failures[source] = current_fails
        if current_fails >= DEFAULT_PARSER_FAILURE_THRESHOLD:
            quarantined[source] = DEFAULT_QUARANTINE_REASON

    return SearchUnitState(
        unit_id=unit_id,
        bootstrapped_at=state.bootstrapped_at if state else None,
        last_collected_at=state.last_collected_at if state else None,
        consecutive_failures=previous_failures + 1,
        completed_sources=state.completed_sources if state else frozenset(),
        pending_sources=state.pending_sources if state else frozenset(),
        last_success_by_source=(dict(state.last_success_by_source) if state else {}),
        source_failures=failures,
        quarantined_sources=quarantined,
        active_run_id=None,
    )


def record_unit_throttled(
    state: SearchUnitState,
    *,
    throttled_sources: frozenset[JobSourceName],
) -> SearchUnitState:
    """Record sources that received transient 429 throttles without quarantine."""
    merged_pending = state.pending_sources | throttled_sources
    return SearchUnitState(
        unit_id=state.unit_id,
        bootstrapped_at=state.bootstrapped_at,
        last_collected_at=state.last_collected_at,
        consecutive_failures=state.consecutive_failures,
        completed_sources=state.completed_sources,
        pending_sources=merged_pending,
        last_success_by_source=dict(state.last_success_by_source),
        source_failures=dict(state.source_failures),
        quarantined_sources=dict(state.quarantined_sources),
        active_run_id=state.active_run_id,
    )


def clear_source_quarantine(
    state: SearchUnitState,
    *,
    source: JobSourceName,
) -> SearchUnitState:
    """Un-park a quarantined source after an update or manual health-check."""
    failures = dict(state.source_failures)
    failures[source] = 0
    quarantined = dict(state.quarantined_sources)
    quarantined.pop(source, None)
    return SearchUnitState(
        unit_id=state.unit_id,
        bootstrapped_at=state.bootstrapped_at,
        last_collected_at=state.last_collected_at,
        consecutive_failures=state.consecutive_failures,
        completed_sources=state.completed_sources,
        pending_sources=state.pending_sources,
        last_success_by_source=dict(state.last_success_by_source),
        source_failures=failures,
        quarantined_sources=quarantined,
        active_run_id=state.active_run_id,
    )


def mark_unit_bootstrapped(
    state: SearchUnitState,
    *,
    bootstrapped_at: datetime,
) -> SearchUnitState:
    """Record that every source has completed the full-window crawl."""
    if state.pending_sources:
        raise ValueError(
            "A unit cannot be marked bootstrapped while a source is pending."
        )
    return SearchUnitState(
        unit_id=state.unit_id,
        bootstrapped_at=_as_utc(bootstrapped_at),
        last_collected_at=state.last_collected_at,
        consecutive_failures=0,
        completed_sources=state.completed_sources,
        pending_sources=frozenset(),
        last_success_by_source=dict(state.last_success_by_source),
        source_failures=dict(state.source_failures),
        quarantined_sources=dict(state.quarantined_sources),
        active_run_id=None,
    )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must include a timezone.")
    return value.astimezone(UTC)
