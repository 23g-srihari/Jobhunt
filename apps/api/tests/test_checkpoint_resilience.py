"""Exhaustive resilience tests for locks, clock skew, and failure isolation."""

import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from jobhunt_api.modules.collection.contracts import (
    CollectionError,
    CollectionErrorCategory,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
    SearchKeywords,
    SearchProfile,
)
from jobhunt_api.modules.collection.job_source import JobSource
from jobhunt_api.modules.collection.planning import (
    CollectionMode,
    CollectionPlanner,
    JsonFileCollectionStateStore,
    PlannedCollectionService,
    ProcessAlreadyRunningError,
    SearchUnit,
    acquire_process_lock,
    clear_source_quarantine,
    record_unit_failure,
    record_unit_success,
)
from tests.test_collection_contracts import make_discovered_job

BASE_TIME = datetime(2026, 11, 14, 12, 0, tzinfo=UTC)


def _make_clock(dt: datetime) -> Callable[[], datetime]:
    return lambda: dt


class StubSource(JobSource):
    def __init__(
        self,
        source_name: JobSourceName,
        result: JobCollectionResult | None = None,
    ) -> None:
        self._source_name = source_name
        self._result = result or JobCollectionResult()

    @property
    def source_name(self) -> JobSourceName:
        return self._source_name

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        return self._result


class TestCheckpointResilience:
    def test_single_instance_lock_prevents_simultaneous_runs(
        self, tmp_path: Path
    ) -> None:
        lock_file = tmp_path / "running.lock"

        with acquire_process_lock(lock_file):
            assert lock_file.exists()
            assert int(lock_file.read_text(encoding="utf-8")) == os.getpid()

            with (
                pytest.raises(ProcessAlreadyRunningError),
                acquire_process_lock(lock_file),
            ):
                pass

        assert not lock_file.exists()

    def test_stale_dead_pid_lock_is_reclaimed_safely(self, tmp_path: Path) -> None:
        lock_file = tmp_path / "running.lock"
        lock_file.write_text("99999999", encoding="utf-8")

        with acquire_process_lock(lock_file):
            assert int(lock_file.read_text(encoding="utf-8")) == os.getpid()

    def test_backward_clock_skew_does_not_crash_or_create_negative_window(
        self, tmp_path: Path
    ) -> None:
        store = JsonFileCollectionStateStore(tmp_path / "state.json")
        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Bengaluru",
            country_code="india",
        )
        store.save_state(
            record_unit_success(
                None,
                unit_id=unit.unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        skewed_past_time = BASE_TIME - timedelta(hours=5)
        planner = CollectionPlanner(store, clock=lambda: skewed_past_time)
        profile = SearchProfile(
            name="Python Profile",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            country_code="india",
        )
        plan = planner.plan([profile])

        assert plan.units[0].mode is CollectionMode.INCREMENTAL
        assert plan.units[0].hours_old >= 1

    def test_unexpected_provider_error_isolates_failure_and_increments_count(
        self, tmp_path: Path
    ) -> None:
        store = JsonFileCollectionStateStore(tmp_path / "state.json")
        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Bengaluru",
            country_code="india",
        )
        initial_state = record_unit_failure(
            None,
            unit_id=unit.unit_id,
            failed_sources=frozenset({JobSourceName.INDEED}),
        )
        assert initial_state.source_failures.get(JobSourceName.INDEED) == 1

        second_state = record_unit_failure(
            initial_state,
            unit_id=unit.unit_id,
            failed_sources=frozenset({JobSourceName.INDEED}),
        )
        assert second_state.source_failures.get(JobSourceName.INDEED) == 2

        job = make_discovered_job(
            job_link="https://www.linkedin.com/jobs/view/999",
            source=JobSourceName.LINKEDIN,
            role="Python",
            company="GoodCo",
        )
        good_source = StubSource(
            JobSourceName.LINKEDIN, JobCollectionResult(jobs=(job,))
        )
        broken_provider = StubSource(
            JobSourceName.INDEED,
            JobCollectionResult(
                errors=(
                    CollectionError(
                        category=CollectionErrorCategory.PROVIDER_ERROR,
                        message="JobSpy parser crashed due to HTML change",
                    ),
                )
            ),
        )

        service = PlannedCollectionService(
            collectors=[good_source, broken_provider],
            state_store=store,
            clock=lambda: BASE_TIME,
        )
        profile = SearchProfile(
            name="Python Profile",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            country_code="india",
        )
        planner = CollectionPlanner(store, clock=lambda: BASE_TIME)
        result = service.execute(planner.plan([profile]))

        assert len(result.jobs) == 1
        assert result.unit_outcomes[0].completed_sources == frozenset(
            {JobSourceName.LINKEDIN}
        )
        assert result.unit_outcomes[0].failed_sources == frozenset(
            {JobSourceName.INDEED}
        )

    def test_quarantine_pauses_broken_source_without_timer_retries_and_isolates_sibling(
        self, tmp_path: Path
    ) -> None:
        store_path = tmp_path / "state.json"
        store = JsonFileCollectionStateStore(store_path)
        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Bengaluru",
            country_code="india",
        )
        state = record_unit_failure(
            None,
            unit_id=unit.unit_id,
            failed_sources=frozenset({JobSourceName.INDEED}),
        )
        state = record_unit_failure(
            state,
            unit_id=unit.unit_id,
            failed_sources=frozenset({JobSourceName.INDEED}),
        )
        state = record_unit_failure(
            state,
            unit_id=unit.unit_id,
            failed_sources=frozenset({JobSourceName.INDEED}),
        )
        assert state.source_failures[JobSourceName.INDEED] == 3
        assert state.is_source_quarantined(JobSourceName.INDEED)
        store.save_state(state)

        planner = CollectionPlanner(store, clock=lambda: BASE_TIME)
        profile = SearchProfile(
            name="Python Profile",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            country_code="india",
        )
        plan = planner.plan([profile])
        planned_unit = plan.units[0]

        assert JobSourceName.INDEED not in planned_unit.sources_to_collect
        assert JobSourceName.LINKEDIN in planned_unit.sources_to_collect
        assert JobSourceName.INDEED in planned_unit.paused_reasons
        assert "Quarantined" in planned_unit.paused_reasons[JobSourceName.INDEED]

        distant_future = BASE_TIME + timedelta(days=7)
        future_planner = CollectionPlanner(store, clock=lambda: distant_future)
        future_plan = future_planner.plan([profile])
        assert JobSourceName.INDEED not in future_plan.units[0].sources_to_collect

        restored_state = clear_source_quarantine(state, source=JobSourceName.INDEED)
        store.save_state(restored_state)
        resumed_plan = planner.plan([profile])
        assert JobSourceName.INDEED in resumed_plan.units[0].sources_to_collect

    def test_empty_results_without_error_does_not_trigger_circuit_breaker(
        self, tmp_path: Path
    ) -> None:
        store = JsonFileCollectionStateStore(tmp_path / "state.json")
        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="NicheKeyword"),
            location="Bengaluru",
            country_code="india",
        )
        clean_state = record_unit_success(
            None,
            unit_id=unit.unit_id,
            completed_sources=frozenset({JobSourceName.INDEED}),
            failed_sources=frozenset(),
            completed_at=BASE_TIME,
        )
        store.save_state(clean_state)
        persisted = store.get_state(unit.unit_id)
        assert persisted is not None
        assert persisted.source_failures.get(JobSourceName.INDEED, 0) == 0
        assert not persisted.is_source_quarantined(JobSourceName.INDEED)

    def test_keyword_retirement_persists_to_file_and_forces_clean_bootstrap(
        self, tmp_path: Path
    ) -> None:
        store_path = tmp_path / "state.json"
        store = JsonFileCollectionStateStore(store_path)
        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="LegacyKeyword"),
            location="Bengaluru",
            country_code="india",
        )
        store.save_state(
            record_unit_success(
                None,
                unit_id=unit.unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )
        store.retire_unit(unit.unit_id)

        reloaded_store = JsonFileCollectionStateStore(store_path)
        assert reloaded_store.is_retired(unit.unit_id)

        planner = CollectionPlanner(reloaded_store, clock=lambda: BASE_TIME)
        profile = SearchProfile(
            name="Re-added Profile",
            keywords_list=(SearchKeywords(keywords="LegacyKeyword"),),
            location="Bengaluru",
            country_code="india",
        )
        plan = planner.plan([profile])

        assert plan.units[0].mode is CollectionMode.BOOTSTRAP

    def test_transient_429_throttle_does_not_quarantine_source(
        self, tmp_path: Path
    ) -> None:
        store = JsonFileCollectionStateStore(tmp_path / "state.json")
        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Bengaluru",
            country_code="india",
        )
        throttled_indeed = StubSource(
            JobSourceName.INDEED,
            JobCollectionResult(
                errors=(
                    CollectionError(
                        category=CollectionErrorCategory.RATE_LIMITED,
                        message="HTTP 429 Too Many Requests",
                        retryable=True,
                    ),
                )
            ),
        )
        good_linkedin = StubSource(
            JobSourceName.LINKEDIN,
            JobCollectionResult(
                jobs=(
                    make_discovered_job(
                        job_link="https://linkedin.com/jobs/view/1",
                        source=JobSourceName.LINKEDIN,
                        role="Python",
                        company="Co",
                    ),
                )
            ),
        )
        profile = SearchProfile(
            name="Python Profile",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            country_code="india",
        )

        for step in range(4):
            run_time = BASE_TIME + timedelta(hours=3 * step)
            service_at_step = PlannedCollectionService(
                collectors=[good_linkedin, throttled_indeed],
                state_store=store,
                clock=_make_clock(run_time),
            )
            planner_at_step = CollectionPlanner(store, clock=_make_clock(run_time))
            service_at_step.execute(planner_at_step.plan([profile]))

        persisted = store.get_state(unit.unit_id)
        assert persisted is not None
        assert not persisted.is_source_quarantined(JobSourceName.INDEED)
        assert persisted.source_failures.get(JobSourceName.INDEED, 0) == 0

    def test_sibling_isolation_and_lookback_debt_auto_recovery(
        self, tmp_path: Path
    ) -> None:
        store = JsonFileCollectionStateStore(tmp_path / "state.json")
        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Bengaluru",
            country_code="india",
        )
        profile = SearchProfile(
            name="Python Profile",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            country_code="india",
        )
        linkedin_job = make_discovered_job(
            job_link="https://linkedin.com/jobs/view/100",
            source=JobSourceName.LINKEDIN,
            role="Python",
            company="Co1",
        )
        indeed_job = make_discovered_job(
            job_link="https://indeed.com/viewjob?jk=200",
            source=JobSourceName.INDEED,
            role="Python",
            company="Co2",
        )
        service_c0 = PlannedCollectionService(
            collectors=[
                StubSource(
                    JobSourceName.LINKEDIN,
                    JobCollectionResult(jobs=(linkedin_job,)),
                ),
                StubSource(
                    JobSourceName.INDEED,
                    JobCollectionResult(jobs=(indeed_job,)),
                ),
            ],
            state_store=store,
            clock=lambda: BASE_TIME,
        )
        service_c0.execute(
            CollectionPlanner(store, clock=lambda: BASE_TIME).plan([profile])
        )

        state_c0 = store.get_state(unit.unit_id)
        assert state_c0 is not None
        assert state_c0.last_success_by_source[JobSourceName.LINKEDIN] == BASE_TIME
        assert state_c0.last_success_by_source[JobSourceName.INDEED] == BASE_TIME

        t_c1 = BASE_TIME + timedelta(hours=3)
        service_c1 = PlannedCollectionService(
            collectors=[
                StubSource(
                    JobSourceName.LINKEDIN,
                    JobCollectionResult(jobs=(linkedin_job,)),
                ),
                StubSource(
                    JobSourceName.INDEED,
                    JobCollectionResult(
                        errors=(
                            CollectionError(
                                category=CollectionErrorCategory.RATE_LIMITED,
                                message="429 Too Many Requests",
                            ),
                        )
                    ),
                ),
            ],
            state_store=store,
            clock=lambda: t_c1,
        )
        res_c1 = service_c1.execute(
            CollectionPlanner(store, clock=lambda: t_c1).plan([profile])
        )
        assert res_c1.unit_outcomes[0].completed_sources == frozenset(
            {JobSourceName.LINKEDIN}
        )
        assert res_c1.unit_outcomes[0].throttled_sources == frozenset(
            {JobSourceName.INDEED}
        )
        assert len(res_c1.jobs) == 1

        state_c1 = store.get_state(unit.unit_id)
        assert state_c1 is not None
        assert state_c1.last_success_by_source[JobSourceName.LINKEDIN] == t_c1
        assert state_c1.last_success_by_source[JobSourceName.INDEED] == BASE_TIME

        t_c2 = BASE_TIME + timedelta(hours=6)
        plan_c2 = CollectionPlanner(store, clock=lambda: t_c2).plan([profile])
        planned_unit = plan_c2.units[0]

        assert planned_unit.hours_old_by_source[JobSourceName.LINKEDIN] == 5
        assert planned_unit.hours_old_by_source[JobSourceName.INDEED] == 8

        service_c2 = PlannedCollectionService(
            collectors=[
                StubSource(
                    JobSourceName.LINKEDIN,
                    JobCollectionResult(jobs=(linkedin_job,)),
                ),
                StubSource(
                    JobSourceName.INDEED,
                    JobCollectionResult(jobs=(indeed_job,)),
                ),
            ],
            state_store=store,
            clock=lambda: t_c2,
        )
        res_c2 = service_c2.execute(plan_c2)
        assert res_c2.unit_outcomes[0].completed_sources == frozenset(
            {JobSourceName.LINKEDIN, JobSourceName.INDEED}
        )
        state_c2 = store.get_state(unit.unit_id)
        assert state_c2 is not None
        assert state_c2.last_success_by_source[JobSourceName.INDEED] == t_c2

    def test_paginated_runner_halts_immediately_on_429_with_throttle_backoff(
        self,
    ) -> None:
        from jobhunt_api.modules.collection.runners import (
            PaginatedSourceRunner,
            PaginationPolicy,
            PaginationTerminationReason,
        )

        class ThrottlingSource(JobSource):
            def __init__(self) -> None:
                self.calls = 0

            @property
            def source_name(self) -> JobSourceName:
                return JobSourceName.INDEED

            def collect_jobs(
                self, search_request: JobSearchRequest
            ) -> JobCollectionResult:
                self.calls += 1
                if self.calls == 1:
                    jobs = tuple(
                        make_discovered_job(
                            job_link=f"https://indeed.com/viewjob?jk={i}",
                            source=JobSourceName.INDEED,
                            role="Python",
                            company="Co",
                        )
                        for i in range(20)
                    )
                    return JobCollectionResult(jobs=jobs)
                return JobCollectionResult(
                    errors=(
                        CollectionError(
                            category=CollectionErrorCategory.RATE_LIMITED,
                            message="HTTP 429 Too Many Requests",
                        ),
                    )
                )

        source = ThrottlingSource()
        runner = PaginatedSourceRunner(
            collector=source,
            policy=PaginationPolicy(mode=CollectionMode.BOOTSTRAP),
            ceiling_generator=lambda: 10,
        )
        request = JobSearchRequest(role="Python", location="Bengaluru", hours_old=24)
        report, reason, _pages = runner.paginate(request)

        assert reason is PaginationTerminationReason.THROTTLE_BACKOFF
        assert source.calls == 2
        assert len(report.jobs) == 20
        assert report.is_throttled
