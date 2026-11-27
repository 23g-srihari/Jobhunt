"""JSON serialization helpers for per-unit collection progress."""

from collections.abc import Mapping
from datetime import UTC, datetime

from ...contracts.sources import JobSourceName
from ..models import SearchUnitState


def _parse_optional_utc(raw: object) -> datetime | None:
    if not raw:
        return None
    return datetime.fromisoformat(str(raw)).astimezone(UTC)


def _parse_source_set(raw: object) -> frozenset[JobSourceName]:
    if not isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset()
    return frozenset(JobSourceName(str(source)) for source in raw)


def _parse_source_timestamps(raw: object) -> dict[JobSourceName, datetime]:
    if not isinstance(raw, Mapping):
        return {}
    return {
        JobSourceName(str(source)): datetime.fromisoformat(str(ts)).astimezone(UTC)
        for source, ts in raw.items()
    }


def _parse_source_ints(raw: object) -> dict[JobSourceName, int]:
    if not isinstance(raw, Mapping):
        return {}
    return {
        JobSourceName(str(source)): int(str(count)) for source, count in raw.items()
    }


def _parse_source_strings(raw: object) -> dict[JobSourceName, str]:
    if not isinstance(raw, Mapping):
        return {}
    return {JobSourceName(str(source)): str(reason) for source, reason in raw.items()}


def serialize_unit_state(state: SearchUnitState) -> dict[str, object]:
    """Convert one SearchUnitState into a JSON-serializable dictionary."""
    return {
        "unit_id": state.unit_id,
        "bootstrapped_at": (
            state.bootstrapped_at.isoformat() if state.bootstrapped_at else None
        ),
        "last_collected_at": (
            state.last_collected_at.isoformat() if state.last_collected_at else None
        ),
        "consecutive_failures": state.consecutive_failures,
        "completed_sources": sorted(s.value for s in state.completed_sources),
        "pending_sources": sorted(s.value for s in state.pending_sources),
        "last_success_by_source": {
            source.value: dt.isoformat()
            for source, dt in sorted(state.last_success_by_source.items())
        },
        "source_failures": {
            source.value: count
            for source, count in sorted(state.source_failures.items())
        },
        "quarantined_sources": {
            source.value: reason
            for source, reason in sorted(state.quarantined_sources.items())
        },
        "active_run_id": state.active_run_id,
    }


def deserialize_unit_state(data: Mapping[str, object]) -> SearchUnitState:
    """Reconstruct one SearchUnitState from a stored JSON mapping."""
    failures_raw = data.get("consecutive_failures", 0)
    active_run_raw = data.get("active_run_id")
    return SearchUnitState(
        unit_id=str(data["unit_id"]),
        bootstrapped_at=_parse_optional_utc(data.get("bootstrapped_at")),
        last_collected_at=_parse_optional_utc(data.get("last_collected_at")),
        consecutive_failures=int(str(failures_raw)) if failures_raw else 0,
        completed_sources=_parse_source_set(data.get("completed_sources")),
        pending_sources=_parse_source_set(data.get("pending_sources")),
        last_success_by_source=_parse_source_timestamps(
            data.get("last_success_by_source")
        ),
        source_failures=_parse_source_ints(data.get("source_failures")),
        quarantined_sources=_parse_source_strings(data.get("quarantined_sources")),
        active_run_id=str(active_run_raw) if active_run_raw else None,
    )
