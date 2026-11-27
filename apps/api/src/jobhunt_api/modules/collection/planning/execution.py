"""Execute a collection plan and checkpoint progress after every unit."""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from ..contracts import DiscoveredJobPosting, JobSearchRequest
from ..contracts.sources import JobSourceName
from ..deduplication.service import deduplicate_job_batch
from ..job_source import JobSource
from ..runners.reporting import SmokeSourceStatus, SourceSmokeReport
from ..runners.runner import SourceSmokeRunner
from .models import CollectionMode, CollectionPlan, PlannedUnit, SearchUnit
from .outcomes import (
    PlannedCollectionResult,
    PlannedUnitOutcome,
    SourceRunSummary,
    UnitOutcomeStatus,
)
from .state import (
    CollectionStateStore,
    mark_unit_bootstrapped,
    mark_unit_started,
    record_unit_failure,
    record_unit_success,
    record_unit_throttled,
)

CollectionClock = Callable[[], datetime]
UnitCompleteHook = Callable[[PlannedUnitOutcome], None]


class PlannedCollectionService:
    """Run a collection plan and record the progress of every unit."""

    def __init__(
        self,
        collectors: Sequence[JobSource],
        state_store: CollectionStateStore,
        *,
        clock: CollectionClock | None = None,
        on_unit_complete: UnitCompleteHook | None = None,
    ) -> None:
        self._runner = SourceSmokeRunner(collectors=collectors)
        self._state_store = state_store
        self._clock = clock or (lambda: datetime.now(UTC))
        self._on_unit_complete = on_unit_complete

    def execute(
        self,
        plan: CollectionPlan,
        *,
        run_id: str | None = None,
        results_wanted: int = 20,
        fetch_descriptions: bool = False,
        should_stop: Callable[[], bool] | None = None,
    ) -> PlannedCollectionResult:
        """Execute planned units until complete or stopped, then deduplicate."""
        effective_run_id = run_id or plan.run_id
        unit_outcomes: list[PlannedUnitOutcome] = []
        collected_jobs: list[DiscoveredJobPosting] = []
        for planned_unit in plan.units:
            if should_stop is not None and should_stop():
                break
            outcome = self._execute_unit(
                planned_unit,
                run_id=effective_run_id,
                results_wanted=results_wanted,
                fetch_descriptions=fetch_descriptions,
            )
            unit_outcomes.append(outcome)
            collected_jobs.extend(outcome.jobs)
            if self._on_unit_complete is not None:
                self._on_unit_complete(outcome)

        deduplication = deduplicate_job_batch(collected_jobs)
        conflict_jobs = tuple(
            conflict.conflicting_versions[0].job for conflict in deduplication.conflicts
        )
        deduplicated_jobs = (
            tuple(version.job for version in deduplication.unique_jobs) + conflict_jobs
        )
        return PlannedCollectionResult(
            plan=plan,
            unit_outcomes=tuple(unit_outcomes),
            jobs=deduplicated_jobs,
            total_raw=len(collected_jobs),
            duplicate_count=deduplication.duplicate_count,
            run_id=effective_run_id,
        )

    def _execute_unit(
        self,
        planned_unit: PlannedUnit,
        *,
        run_id: str,
        results_wanted: int,
        fetch_descriptions: bool,
    ) -> PlannedUnitOutcome:
        unit_id = planned_unit.unit.unit_id
        stored_state = self._state_store.get_state(unit_id)
        self._state_store.save_state(
            mark_unit_started(stored_state, unit_id=unit_id, run_id=run_id)
        )

        requests = {
            source: JobSearchRequest(
                role=planned_unit.unit.search_term,
                location=planned_unit.unit.location,
                hours_old=planned_unit.hours_old_by_source[source],
                results_wanted=results_wanted,
                fetch_descriptions=fetch_descriptions,
                country_code=planned_unit.unit.country_code,
            )
            for source in planned_unit.sources_to_collect
        }
        report = self._runner.run_requests(requests)

        completed_sources = frozenset(
            source_report.source
            for source_report in report.source_reports
            if source_report.status is not SmokeSourceStatus.FAILED
        )
        failed_sources = frozenset(
            source_report.source
            for source_report in report.source_reports
            if source_report.status is SmokeSourceStatus.FAILED
        )
        throttled_sources = frozenset(
            source_report.source
            for source_report in report.source_reports
            if source_report.status is SmokeSourceStatus.FAILED
            and source_report.is_throttled
        )
        self._checkpoint(
            unit_id=unit_id,
            mode=planned_unit.mode,
            completed_sources=completed_sources,
            failed_sources=failed_sources,
            throttled_sources=throttled_sources,
        )

        jobs = tuple(
            job for source_report in report.source_reports for job in source_report.jobs
        )
        return PlannedUnitOutcome(
            unit=planned_unit.unit,
            mode=planned_unit.mode,
            hours_old_by_source=dict(planned_unit.hours_old_by_source),
            status=_unit_status(report.source_reports),
            completed_sources=completed_sources,
            failed_sources=failed_sources,
            jobs=jobs,
            total_raw=len(jobs),
            duplicate_count=sum(
                source_report.duplicate_job_id_count
                for source_report in report.source_reports
            ),
            source_summaries=tuple(
                _summarize_source(planned_unit.unit, source_report)
                for source_report in report.source_reports
            ),
            throttled_sources=throttled_sources,
        )

    def _checkpoint(
        self,
        *,
        unit_id: str,
        mode: CollectionMode,
        completed_sources: frozenset[JobSourceName],
        failed_sources: frozenset[JobSourceName],
        throttled_sources: frozenset[JobSourceName] = frozenset(),
    ) -> None:
        """Write progress for one finished unit, preserving per-source debt."""
        stored_state = self._state_store.get_state(unit_id)
        structural_failures = failed_sources - throttled_sources
        if not completed_sources:
            failed_state = record_unit_failure(
                stored_state,
                unit_id=unit_id,
                failed_sources=structural_failures,
            )
            if throttled_sources:
                failed_state = record_unit_throttled(
                    failed_state,
                    throttled_sources=throttled_sources,
                )
            self._state_store.save_state(failed_state)
            return

        if mode is CollectionMode.BOOTSTRAP and self._state_store.is_retired(unit_id):
            stored_state = None
            self._state_store.clear_retirement(unit_id)

        sources_owing_bootstrap = (
            structural_failures if mode is CollectionMode.BOOTSTRAP else frozenset()
        )
        updated_state = record_unit_success(
            stored_state,
            unit_id=unit_id,
            completed_sources=completed_sources,
            failed_sources=sources_owing_bootstrap,
            completed_at=self._clock().astimezone(UTC),
        )
        if throttled_sources and mode is CollectionMode.BOOTSTRAP:
            updated_state = record_unit_throttled(
                updated_state,
                throttled_sources=throttled_sources,
            )

        if mode is CollectionMode.BOOTSTRAP and not updated_state.pending_sources:
            updated_state = mark_unit_bootstrapped(
                updated_state,
                bootstrapped_at=self._clock().astimezone(UTC),
            )
        self._state_store.save_state(updated_state)


def _unit_status(source_reports: Sequence[SourceSmokeReport]) -> UnitOutcomeStatus:
    statuses = [source_report.status for source_report in source_reports]
    if not statuses or all(status is SmokeSourceStatus.FAILED for status in statuses):
        return UnitOutcomeStatus.FAILED
    if all(status is SmokeSourceStatus.COMPLETED for status in statuses):
        return UnitOutcomeStatus.COMPLETED
    return UnitOutcomeStatus.PARTIAL


def _summarize_source(
    unit: SearchUnit,
    source_report: SourceSmokeReport,
) -> SourceRunSummary:
    return SourceRunSummary(
        keyword_group=unit.search_term,
        source=source_report.source.value,
        status=source_report.status.value,
        found=source_report.result_count,
        elapsed_seconds=source_report.elapsed_seconds,
        errors=tuple(error.message for error in source_report.errors),
        warnings=tuple(warning.message for warning in source_report.warnings),
    )
