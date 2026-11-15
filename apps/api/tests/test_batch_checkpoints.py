"""Tests for batch checkpoints, run tracking, and file persistence."""

from datetime import UTC, datetime
from pathlib import Path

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
    SearchUnit,
    SearchUnitState,
    UnitOutcomeStatus,
    mark_unit_started,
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
        self.call_count = 0

    @property
    def source_name(self) -> JobSourceName:
        return self._source_name

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        self.call_count += 1
        return self._result


def _make_unit(term: str = "Python Backend") -> SearchUnit:
    return SearchUnit.from_keywords(
        SearchKeywords(keywords=term),
        location="Bengaluru",
        country_code="india",
    )


class TestJsonFileCollectionStateStore:
    def test_initializes_cleanly_when_file_does_not_exist(self, tmp_path: Path) -> None:
        store_path = tmp_path / "sub" / "state.json"
        store = JsonFileCollectionStateStore(store_path)

        assert store.list_states() == ()
        assert store.get_state("nonexistent") is None
        assert not store.is_retired("nonexistent")

    def test_saves_and_persists_state_atomically_to_disk(self, tmp_path: Path) -> None:
        store_path = tmp_path / "state.json"
        store = JsonFileCollectionStateStore(store_path)
        unit = _make_unit()

        state = SearchUnitState(
            unit_id=unit.unit_id,
            bootstrapped_at=BASE_TIME,
            last_collected_at=BASE_TIME,
            completed_sources=frozenset({JobSourceName.LINKEDIN}),
            pending_sources=frozenset({JobSourceName.INDEED}),
            last_success_by_source={JobSourceName.LINKEDIN: BASE_TIME},
            source_failures={JobSourceName.INDEED: 2},
            quarantined_sources={JobSourceName.INDEED: "Broken parser"},
        )
        store.save_state(state)

        assert store_path.exists()
        reloaded = JsonFileCollectionStateStore(store_path)
        persisted = reloaded.get_state(unit.unit_id)

        assert persisted is not None
        assert persisted.unit_id == unit.unit_id
        assert persisted.bootstrapped_at == BASE_TIME
        assert persisted.completed_sources == frozenset({JobSourceName.LINKEDIN})
        assert persisted.pending_sources == frozenset({JobSourceName.INDEED})
        assert persisted.last_success_by_source == {JobSourceName.LINKEDIN: BASE_TIME}
        assert persisted.source_failures == {JobSourceName.INDEED: 2}
        assert persisted.quarantined_sources == {JobSourceName.INDEED: "Broken parser"}

    def test_persists_retirements_across_reloads(self, tmp_path: Path) -> None:
        store_path = tmp_path / "state.json"
        store = JsonFileCollectionStateStore(store_path)
        unit_id = "test_unit_123"

        store.retire_unit(unit_id)
        assert store.is_retired(unit_id)

        reloaded = JsonFileCollectionStateStore(store_path)
        assert reloaded.is_retired(unit_id)

        reloaded.clear_retirement(unit_id)
        assert not reloaded.is_retired(unit_id)

        reloaded_again = JsonFileCollectionStateStore(store_path)
        assert not reloaded_again.is_retired(unit_id)

    def test_recovers_gracefully_from_corrupted_json_file(self, tmp_path: Path) -> None:
        store_path = tmp_path / "state.json"
        store_path.write_text("{corrupt: json content", encoding="utf-8")

        store = JsonFileCollectionStateStore(store_path)
        assert store.list_states() == ()


class TestBatchCheckpointsAndRunTracking:
    def test_plan_and_result_generate_and_carry_unique_run_id(
        self, tmp_path: Path
    ) -> None:
        store = JsonFileCollectionStateStore(tmp_path / "state.json")
        profile = SearchProfile(
            name="Backend",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            country_code="india",
        )
        planner = CollectionPlanner(store, clock=lambda: BASE_TIME)
        plan = planner.plan([profile])

        assert plan.run_id is not None
        assert len(plan.run_id) >= 16

        service = PlannedCollectionService(
            collectors=[StubSource(JobSourceName.LINKEDIN)],
            state_store=store,
            clock=lambda: BASE_TIME,
        )
        result = service.execute(plan)

        assert result.effective_run_id == plan.run_id

    def test_unit_transitions_to_in_progress_before_completion(
        self, tmp_path: Path
    ) -> None:
        unit = _make_unit()
        started_state = mark_unit_started(None, unit_id=unit.unit_id, run_id="run_abc")

        assert started_state.active_run_id == "run_abc"
        assert started_state.completed_sources == frozenset()
        assert started_state.pending_sources == frozenset()

        finished_state = record_unit_success(
            started_state,
            unit_id=unit.unit_id,
            completed_sources=frozenset({JobSourceName.LINKEDIN}),
            failed_sources=frozenset(),
            completed_at=BASE_TIME,
        )

        assert finished_state.active_run_id is None
        assert finished_state.completed_sources == frozenset({JobSourceName.LINKEDIN})

    def test_reloads_persisted_checkpoints_and_plans_only_pending_debt(
        self, tmp_path: Path
    ) -> None:
        store_path = tmp_path / "state.json"
        store = JsonFileCollectionStateStore(store_path)
        unit = _make_unit()

        partial_state = record_unit_success(
            None,
            unit_id=unit.unit_id,
            completed_sources=frozenset({JobSourceName.LINKEDIN}),
            failed_sources=frozenset({JobSourceName.INDEED}),
            completed_at=BASE_TIME,
        )
        store.save_state(partial_state)

        reloaded_store = JsonFileCollectionStateStore(store_path)
        planner = CollectionPlanner(reloaded_store, clock=lambda: BASE_TIME)
        profile = SearchProfile(
            name="Backend",
            keywords_list=(SearchKeywords(keywords=unit.search_term),),
            location=unit.location,
            country_code=unit.country_code,
        )
        plan = planner.plan([profile])

        assert len(plan.units) == 1
        planned_unit = plan.units[0]
        assert planned_unit.mode is CollectionMode.BOOTSTRAP
        assert planned_unit.sources_to_collect == frozenset({JobSourceName.INDEED})

    def test_abnormal_interruption_leaves_run_id_for_clean_recovery(
        self, tmp_path: Path
    ) -> None:
        store_path = tmp_path / "state.json"
        store = JsonFileCollectionStateStore(store_path)
        unit = _make_unit()

        interrupted = mark_unit_started(
            None, unit_id=unit.unit_id, run_id="crashed_run"
        )
        store.save_state(interrupted)

        reloaded = JsonFileCollectionStateStore(store_path)
        loaded_state = reloaded.get_state(unit.unit_id)
        assert loaded_state is not None
        assert loaded_state.active_run_id == "crashed_run"

        planner = CollectionPlanner(reloaded, clock=lambda: BASE_TIME)
        profile = SearchProfile(
            name="Backend",
            keywords_list=(SearchKeywords(keywords=unit.search_term),),
            location=unit.location,
            country_code=unit.country_code,
        )
        fresh_plan = planner.plan([profile])
        assert len(fresh_plan.units) == 1
        assert fresh_plan.units[0].mode is CollectionMode.BOOTSTRAP

    def test_planned_collection_service_deduplicates_across_sources_in_unit(
        self, tmp_path: Path
    ) -> None:
        store = JsonFileCollectionStateStore(tmp_path / "state.json")
        shared_url = "https://www.company.com/jobs/101"
        job_li = make_discovered_job(
            job_link=shared_url,
            source=JobSourceName.LINKEDIN,
            role="Python Developer",
            company="Tech Corp",
        )
        job_in = make_discovered_job(
            job_link=shared_url,
            source=JobSourceName.LINKEDIN,
            role="Python Developer",
            company="Tech Corp",
        )

        service = PlannedCollectionService(
            collectors=[
                StubSource(
                    JobSourceName.LINKEDIN,
                    JobCollectionResult(jobs=(job_li, job_in)),
                ),
            ],
            state_store=store,
            clock=lambda: BASE_TIME,
        )
        profile = SearchProfile(
            name="Backend",
            keywords_list=(SearchKeywords(keywords="Python Developer"),),
            location="Bengaluru",
            country_code="india",
        )
        planner = CollectionPlanner(store, clock=lambda: BASE_TIME)
        plan = planner.plan([profile])

        result = service.execute(plan)
        assert result.total_raw == 2
        assert len(result.jobs) == 1
        assert result.duplicate_count == 1

    def test_partial_unit_outcome_persists_debt_while_keeping_successful_jobs(
        self, tmp_path: Path
    ) -> None:
        store = JsonFileCollectionStateStore(tmp_path / "state.json")
        good_job = make_discovered_job(
            job_link="https://www.linkedin.com/jobs/view/555",
            source=JobSourceName.LINKEDIN,
            role="FastAPI Engineer",
            company="InnovateCorp",
        )
        good_source = StubSource(
            JobSourceName.LINKEDIN, JobCollectionResult(jobs=(good_job,))
        )
        throttled_source = StubSource(
            JobSourceName.INDEED,
            JobCollectionResult(
                errors=(
                    CollectionError(
                        category=CollectionErrorCategory.RATE_LIMITED,
                        message="Indeed 429 Throttle",
                    ),
                )
            ),
        )

        service = PlannedCollectionService(
            collectors=[good_source, throttled_source],
            state_store=store,
            clock=lambda: BASE_TIME,
        )
        profile = SearchProfile(
            name="Backend",
            keywords_list=(SearchKeywords(keywords="FastAPI Engineer"),),
            location="Bengaluru",
            country_code="india",
        )
        planner = CollectionPlanner(store, clock=lambda: BASE_TIME)
        plan = planner.plan([profile])

        result = service.execute(plan)
        assert len(result.unit_outcomes) == 1
        outcome = result.unit_outcomes[0]
        assert outcome.status is UnitOutcomeStatus.PARTIAL
        assert outcome.completed_sources == frozenset({JobSourceName.LINKEDIN})
        assert outcome.failed_sources == frozenset({JobSourceName.INDEED})
        assert len(result.jobs) == 1

        persisted = store.get_state(outcome.unit.unit_id)
        assert persisted is not None
        assert persisted.completed_sources == frozenset({JobSourceName.LINKEDIN})
        assert persisted.pending_sources == frozenset({JobSourceName.INDEED})
