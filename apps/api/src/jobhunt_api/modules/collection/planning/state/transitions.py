"""Pure transitions of the per-unit collection progress record."""

from datetime import UTC, datetime

from ...contracts.sources import JobSourceName
from ..models import SearchUnitState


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
    )


def record_unit_failure(
    state: SearchUnitState | None,
    *,
    unit_id: str,
) -> SearchUnitState:
    """Record a collection run in which no source completed."""
    previous_failures = state.consecutive_failures if state else 0
    return SearchUnitState(
        unit_id=unit_id,
        bootstrapped_at=state.bootstrapped_at if state else None,
        last_collected_at=state.last_collected_at if state else None,
        consecutive_failures=previous_failures + 1,
        completed_sources=state.completed_sources if state else frozenset(),
        pending_sources=state.pending_sources if state else frozenset(),
        last_success_by_source=(dict(state.last_success_by_source) if state else {}),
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
    )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must include a timezone.")
    return value.astimezone(UTC)
