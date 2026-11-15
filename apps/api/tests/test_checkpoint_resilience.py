"""Exhaustive resilience tests for locks, clock skew, and failure isolation."""

import os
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
