"""Decide which search units to collect and their lookback windows."""

import math
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from ..contracts import CollectionSettings, SearchProfile
from ..contracts.sources import JobSourceName
from .models import (
    CollectionMode,
    CollectionPlan,
    PlannedUnit,
    SearchUnit,
    SearchUnitState,
)
from .state import CollectionStateStore

CollectionClock = Callable[[], datetime]

_SECONDS_PER_HOUR = 3600
_SECONDS_PER_MINUTE = 60
_MINIMUM_LOOKBACK_HOURS = 1


class CollectionPlanner:
    """Choose the collection mode and lookback window for each search unit."""

    def __init__(
        self,
        state_store: CollectionStateStore,
        *,
        settings: CollectionSettings | None = None,
        clock: CollectionClock | None = None,
    ) -> None:
        self._state_store = state_store
        self._settings = settings or CollectionSettings()
        self._clock = clock or (lambda: datetime.now(UTC))

    def plan(self, profiles: Sequence[SearchProfile]) -> CollectionPlan:
        """Choose a mode and lookback window for every search unit."""
        planned_at = self._clock().astimezone(UTC)
        planned_units = tuple(
            self._plan_unit(unit, planned_at)
            for unit in sorted(
                _all_units(profiles, active_only=True),
                key=lambda candidate: candidate.unit_id,
            )
        )
        return CollectionPlan(planned_at=planned_at, units=planned_units)

    def synchronize_retirements(self, profiles: Sequence[SearchProfile]) -> None:
        """Mark every known unit that no profile references any more."""
        referenced_unit_ids = {
            unit.unit_id for unit in _all_units(profiles, active_only=False)
        }
        for state in self._state_store.list_states():
            if state.unit_id not in referenced_unit_ids:
                self._state_store.retire_unit(state.unit_id)

    def _plan_unit(self, unit: SearchUnit, planned_at: datetime) -> PlannedUnit:
        state = self._state_store.get_state(unit.unit_id)
        if self._requires_bootstrap(unit, state):
            raw_sources = self._bootstrap_sources(unit, state)
            sources, paused = self._filter_quarantined_sources(raw_sources, state)
            return PlannedUnit(
                unit=unit,
                mode=CollectionMode.BOOTSTRAP,
                planned_at=planned_at,
                sources_to_collect=sources,
                hours_old_by_source={
                    source: self._settings.bootstrap_window_hours for source in sources
                },
                paused_reasons=paused,
            )
        raw_sources = frozenset(JobSourceName)
        sources, paused = self._filter_quarantined_sources(raw_sources, state)
        return PlannedUnit(
            unit=unit,
            mode=CollectionMode.INCREMENTAL,
            planned_at=planned_at,
            sources_to_collect=sources,
            hours_old_by_source={
                source: self._incremental_lookback_hours(
                    planned_at,
                    self._source_watermark(state, source),
                )
                for source in sources
            },
            paused_reasons=paused,
        )

    def _filter_quarantined_sources(
        self,
        sources: frozenset[JobSourceName],
        state: SearchUnitState | None,
    ) -> tuple[frozenset[JobSourceName], dict[JobSourceName, str]]:
        if state is None:
            return sources, {}
        active: list[JobSourceName] = []
        paused: dict[JobSourceName, str] = {}
        for source in sorted(sources):
            if state.is_source_quarantined(source):
                reason = state.quarantined_sources[source]
                fails = state.source_failures.get(source, 0)
                paused[source] = (
                    f"Quarantined: {reason} ({fails} consecutive failures). "
                    "Paused until library update or manual health-check."
                )
            else:
                active.append(source)
        if not active:
            first_source = min(sources, key=lambda s: s.value)
            return frozenset({first_source}), paused
        return frozenset(active), paused

    def _requires_bootstrap(
        self,
        unit: SearchUnit,
        state: SearchUnitState | None,
    ) -> bool:
        if state is None:
            return True
        if self._state_store.is_retired(unit.unit_id):
            return True
        if _collection_watermark(state) is None:
            return True
        return bool(state.pending_sources)

    def _bootstrap_sources(
        self,
        unit: SearchUnit,
        state: SearchUnitState | None,
    ) -> frozenset[JobSourceName]:
        if state is None or self._state_store.is_retired(unit.unit_id):
            return frozenset(JobSourceName)
        return state.pending_sources or frozenset(JobSourceName)

    def _source_watermark(
        self,
        state: SearchUnitState | None,
        source: JobSourceName,
    ) -> datetime:
        """Return the timestamp one source's next window is measured from."""
        if state is not None:
            source_watermark = state.last_success_by_source.get(source)
            if source_watermark is not None:
                return source_watermark
        watermark = _collection_watermark(state) if state is not None else None
        if watermark is None:
            raise ValueError("A collected unit must have a collection timestamp.")
        return watermark

    def _incremental_lookback_hours(
        self,
        planned_at: datetime,
        watermark: datetime,
    ) -> int:
        """Return the lookback window in hours, including the overlap buffer."""
        elapsed_seconds = max((planned_at - watermark).total_seconds(), 0.0)
        window_seconds = (
            elapsed_seconds
            + self._settings.incremental_overlap_minutes * _SECONDS_PER_MINUTE
        )
        lookback_hours = math.ceil(window_seconds / _SECONDS_PER_HOUR)
        bounded_hours = min(
            max(lookback_hours, _MINIMUM_LOOKBACK_HOURS),
            self._settings.bootstrap_window_hours,
        )
        return int(bounded_hours)


def _all_units(
    profiles: Sequence[SearchProfile],
    *,
    active_only: bool,
) -> tuple[SearchUnit, ...]:
    units: dict[str, SearchUnit] = {}
    for profile in profiles:
        if active_only and not profile.active:
            continue
        for keywords in profile.keywords_list:
            unit = SearchUnit.from_keywords(
                keywords,
                location=profile.location,
                country_code=profile.country_code,
            )
            units.setdefault(unit.unit_id, unit)
    return tuple(units.values())


def _collection_watermark(state: SearchUnitState) -> datetime | None:
    return state.last_collected_at or state.bootstrapped_at
