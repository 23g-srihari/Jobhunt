"""Exhaustive tests for per-keyword-group planning, progress, and execution."""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.contracts import (
    CollectionError,
    CollectionErrorCategory,
    CollectionSettings,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
    SearchKeywords,
    SearchProfile,
)
from jobhunt_api.modules.collection.job_source import JobSource
from jobhunt_api.modules.collection.planning import (
    CollectionMode,
    CollectionPlan,
    CollectionPlanner,
    InMemoryCollectionStateStore,
    PlannedCollectionResult,
    PlannedCollectionService,
    PlannedUnit,
    SearchUnit,
    SearchUnitState,
    UnitOutcomeStatus,
    build_unit_id,
    mark_unit_bootstrapped,
    record_unit_failure,
    record_unit_success,
)
from jobhunt_api.modules.collection.search_profile.service import SearchProfileService
from tests.test_collection_contracts import make_discovered_job

BASE_TIME = datetime(2026, 11, 14, 12, 0, tzinfo=UTC)
BOOTSTRAP_HOURS = 360
OVERLAP_HOURS = 2


class MutableClock:
    """Controllable clock so window arithmetic is exact."""

    def __init__(self, now: datetime) -> None:
        """Start the clock at the given moment."""

        self.now = now

    def __call__(self) -> datetime:
        """Return the current moment."""

        return self.now

    def advance(self, **kwargs: float) -> None:
        """Move the clock forward."""

        self.now += timedelta(**kwargs)


def make_profile(
    keyword_groups: Sequence[str],
    *,
    location: str = "Bengaluru",
    country_code: str = "india",
    active: bool = True,
    name: str = "Test profile",
) -> SearchProfile:
    """Build a search profile from keyword groups."""

    return SearchProfile(
        name=name,
        keywords_list=tuple(SearchKeywords(keywords=group) for group in keyword_groups),
        location=location,
        country_code=country_code,
        active=active,
    )


class RecordingSource(JobSource):
    """Deterministic source that records every request it receives."""

    def __init__(
        self,
        source_name: JobSourceName,
        responder: Callable[[JobSearchRequest], JobCollectionResult] | None = None,
    ) -> None:
        """Accept a source name and an optional responder."""

        self._source_name = source_name
        self._responder = responder or (lambda request: JobCollectionResult())
        self.requests: list[JobSearchRequest] = []

    @property
    def source_name(self) -> JobSourceName:
        """Return the identity of this source."""

        return self._source_name

    @property
    def responder(self) -> Callable[[JobSearchRequest], JobCollectionResult]:
        """Return the function that produces this source's result."""

        return self._responder

    @responder.setter
    def responder(
        self, value: Callable[[JobSearchRequest], JobCollectionResult]
    ) -> None:
        """Replace the responder."""

        self._responder = value

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        """Return the configured result and record the request."""

        self.requests.append(search_request)
        return self._responder(search_request)


def completed_with(jobs: Sequence[Any] = ()) -> Callable[..., JobCollectionResult]:
    """Build a responder that succeeds with the given jobs."""

    return lambda request: JobCollectionResult(jobs=tuple(jobs))


def failing_source() -> Callable[..., JobCollectionResult]:
    """Build a responder that always fails."""

    def responder(request: JobSearchRequest) -> JobCollectionResult:
        raise RuntimeError("provider payload must not leak")

    return responder


def partial_source(jobs: Sequence[Any] = ()) -> Callable[..., JobCollectionResult]:
    """Build a responder that succeeds with jobs but reports an error."""

    def responder(request: JobSearchRequest) -> JobCollectionResult:
        return JobCollectionResult(
            jobs=tuple(jobs),
            errors=(
                CollectionError(
                    category=CollectionErrorCategory.RATE_LIMITED,
                    message="Source throttled.",
                    retryable=True,
                ),
            ),
        )

    return responder


# ── Unit identity ─────────────────────────────────────────────────────────────


class TestSearchUnitIdentity:
    """The identity rules that decide when a keyword needs a fresh crawl."""

    def test_identical_search_tuple_produces_identical_unit_id(self) -> None:
        """The same query must always resolve to the same unit."""

        first = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python, Backend"),
            location="Bengaluru",
            country_code="india",
        )
        second = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python,   Backend"),
            location="  Bengaluru ",
            country_code=" INDIA ",
        )

        assert first.unit_id == second.unit_id

    def test_new_keyword_group_gets_a_new_unit_id(self) -> None:
        """A different keyword must not inherit the old unit's history."""

        python = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python, Backend"),
            location="Bengaluru",
            country_code="india",
        )
        django = SearchUnit.from_keywords(
            SearchKeywords(keywords="Django, FastAPI"),
            location="Bengaluru",
            country_code="india",
        )

        assert python.unit_id != django.unit_id

    def test_different_location_gets_a_new_unit_id(self) -> None:
        """A different market is a different set of postings."""

        bengaluru = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Bengaluru",
            country_code="india",
        )
        mumbai = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Mumbai",
            country_code="india",
        )

        assert bengaluru.unit_id != mumbai.unit_id

    def test_different_country_gets_a_new_unit_id(self) -> None:
        """A different country is a different set of postings."""

        india = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Bengaluru",
            country_code="india",
        )
        usa = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Bengaluru",
            country_code="usa",
        )

        assert india.unit_id != usa.unit_id

    def test_keyword_case_does_not_create_a_new_unit(self) -> None:
        """Case does not change what the boards return."""

        upper = SearchUnit.from_keywords(
            SearchKeywords(keywords="RAG Pipelines"),
            location="Bengaluru",
            country_code="india",
        )
        lower = SearchUnit.from_keywords(
            SearchKeywords(keywords="rag pipelines"),
            location="bengaluru",
            country_code="india",
        )

        assert upper.unit_id == lower.unit_id

    def test_internal_whitespace_does_not_create_a_new_unit(self) -> None:
        """Repeated spaces are collapsed so one keyword stays one unit."""

        spaced = SearchUnit.from_keywords(
            SearchKeywords(keywords="rag   pipeline"),
            location="Bengaluru",
            country_code="india",
        )
        single = SearchUnit.from_keywords(
            SearchKeywords(keywords="rag pipeline"),
            location="Bengaluru",
            country_code="india",
        )

        assert spaced.unit_id == single.unit_id
        assert spaced.search_term == "rag pipeline"

    def test_reordering_terms_creates_a_new_unit(self) -> None:
        """Term order changes the query string sent to the boards."""

        forward = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python, Backend"),
            location="Bengaluru",
            country_code="india",
        )
        reversed_order = SearchUnit.from_keywords(
            SearchKeywords(keywords="Backend, Python"),
            location="Bengaluru",
            country_code="india",
        )

        assert forward.unit_id != reversed_order.unit_id

    def test_unit_id_is_full_sha256_hex(self) -> None:
        """The identity must be a stable, opaque, fixed-length hash."""

        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Bengaluru",
            country_code="india",
        )

        assert len(unit.unit_id) == 64
        int(unit.unit_id, 16)
        assert unit.unit_id == build_unit_id(
            search_term="Python",
            location="Bengaluru",
            country_code="india",
        )

    def test_search_term_is_space_joined_and_trimmed(self) -> None:
        """One keyword group becomes one free-text query."""

        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="Full Stack Developer, Python"),
            location="Bengaluru",
            country_code="india",
        )

        assert unit.search_term == "Full Stack Developer Python"

    def test_country_code_is_normalized_on_the_unit(self) -> None:
        """The country must be stored in one canonical form."""

        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Bengaluru",
            country_code=" INDIA ",
        )

        assert unit.country_code == "india"


# ── Planner ───────────────────────────────────────────────────────────────────


class TestCollectionPlanner:
    """The rules that choose between a full-window and an incremental crawl."""

    def make_planner(
        self,
        clock: MutableClock,
        *,
        store: InMemoryCollectionStateStore | None = None,
        settings: CollectionSettings | None = None,
    ) -> tuple[CollectionPlanner, InMemoryCollectionStateStore]:
        """Build a planner with a controllable clock."""

        state_store = store or InMemoryCollectionStateStore()
        return (
            CollectionPlanner(state_store, settings=settings, clock=clock),
            state_store,
        )

    def test_first_run_bootstraps_every_unit_for_fifteen_days(self) -> None:
        """A keyword never collected must fetch its whole history."""

        clock = MutableClock(BASE_TIME)
        planner, _ = self.make_planner(clock)

        plan = planner.plan([make_profile(["Python, Backend", "Django"])])

        assert len(plan.units) == 2
        assert all(
            planned_unit.mode is CollectionMode.BOOTSTRAP for planned_unit in plan.units
        )
        assert all(
            planned_unit.hours_old == BOOTSTRAP_HOURS for planned_unit in plan.units
        )

    def test_new_keyword_group_bootstraps_only_itself(self) -> None:
        """Adding one keyword must not disturb the collected siblings."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        first_plan = planner.plan([make_profile(["Python, Backend"])])
        store.save_state(
            record_unit_success(
                None,
                unit_id=first_plan.units[0].unit.unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )
        clock.advance(hours=2)

        second_plan = planner.plan(
            [make_profile(["Python, Backend", "Django, FastAPI"])]
        )
        by_term = {unit.unit.search_term: unit for unit in second_plan.units}

        assert by_term["Python Backend"].mode is CollectionMode.INCREMENTAL
        assert by_term["Django FastAPI"].mode is CollectionMode.BOOTSTRAP
        assert by_term["Django FastAPI"].hours_old == BOOTSTRAP_HOURS

    def test_incremental_window_covers_the_gap_plus_the_overlap(self) -> None:
        """The window must cover the missed hours and the overlap buffer."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        profile = make_profile(["Python"])
        unit_id = planner.plan([profile]).units[0].unit.unit_id
        store.save_state(
            record_unit_success(
                None,
                unit_id=unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        clock.advance(hours=2, minutes=1)
        plan = planner.plan([profile])

        assert plan.units[0].mode is CollectionMode.INCREMENTAL
        assert plan.units[0].hours_old == 5

    def test_incremental_unit_names_every_source_explicitly(self) -> None:
        """An incremental plan must list its sources, never an empty set."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        profile = make_profile(["Python"])
        unit_id = planner.plan([profile]).units[0].unit.unit_id
        store.save_state(
            record_unit_success(
                None,
                unit_id=unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        plan = planner.plan([profile])

        assert plan.units[0].mode is CollectionMode.INCREMENTAL
        assert plan.units[0].sources_to_collect == frozenset(JobSourceName)

    def test_a_planned_unit_cannot_have_zero_sources(self) -> None:
        """An empty source set must be unrepresentable, not reinterpreted."""

        unit = SearchUnit.from_keywords(
            SearchKeywords(keywords="Python"),
            location="Bengaluru",
            country_code="india",
        )

        with pytest.raises(ValidationError):
            PlannedUnit(
                unit=unit,
                mode=CollectionMode.BOOTSTRAP,
                planned_at=BASE_TIME,
                sources_to_collect=frozenset(),
                hours_old_by_source={},
            )

    def test_incremental_window_is_clamped_to_the_bootstrap_maximum(self) -> None:
        """A long outage must never request history older than the window."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        profile = make_profile(["Python"])
        unit_id = planner.plan([profile]).units[0].unit.unit_id
        store.save_state(
            record_unit_success(
                None,
                unit_id=unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        clock.advance(days=30)
        plan = planner.plan([profile])

        assert plan.units[0].hours_old == BOOTSTRAP_HOURS

    def test_incremental_window_has_a_one_hour_floor(self) -> None:
        """Two runs seconds apart must still request a usable window."""

        clock = MutableClock(BASE_TIME)
        settings = CollectionSettings(incremental_overlap_minutes=60)
        planner, store = self.make_planner(clock, settings=settings)
        profile = make_profile(["Python"])
        unit_id = planner.plan([profile]).units[0].unit.unit_id
        store.save_state(
            record_unit_success(
                None,
                unit_id=unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        plan = planner.plan([profile])

        assert plan.units[0].hours_old == 1

    def test_a_pending_source_keeps_the_unit_in_bootstrap(self) -> None:
        """A source that failed its full-window crawl must still be owed."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        profile = make_profile(["Python"])
        unit_id = planner.plan([profile]).units[0].unit.unit_id
        store.save_state(
            SearchUnitState(
                unit_id=unit_id,
                completed_sources=frozenset({JobSourceName.LINKEDIN}),
                pending_sources=frozenset({JobSourceName.INDEED}),
            )
        )

        plan = planner.plan([profile])

        assert plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert plan.units[0].hours_old == BOOTSTRAP_HOURS
        assert plan.units[0].sources_to_collect == frozenset({JobSourceName.INDEED})

    def test_a_retired_unit_bootstraps_again(self) -> None:
        """A keyword that was removed and re-added must refetch its history."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        profile = make_profile(["Python"])
        unit_id = planner.plan([profile]).units[0].unit.unit_id
        store.save_state(
            record_unit_success(
                None,
                unit_id=unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )
        store.retire_unit(unit_id)

        plan = planner.plan([profile])

        assert plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert plan.units[0].hours_old == BOOTSTRAP_HOURS

    def test_removing_a_keyword_retires_its_unit(self) -> None:
        """A unit that disappears from every profile must be remembered."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        original = make_profile(["Python", "Django"])
        for planned_unit in planner.plan([original]).units:
            store.save_state(
                record_unit_success(
                    None,
                    unit_id=planned_unit.unit.unit_id,
                    completed_sources=frozenset(JobSourceName),
                    failed_sources=frozenset(),
                    completed_at=BASE_TIME,
                )
            )

        remaining = [make_profile(["Python"])]
        planner.synchronize_retirements(remaining)
        planner.plan(remaining)

        retired = [
            state.unit_id
            for state in store.list_states()
            if store.is_retired(state.unit_id)
        ]
        assert len(retired) == 1

    def test_planning_alone_never_changes_stored_state(self) -> None:
        """A preview must not be able to retire anything."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        original = make_profile(["Python", "Django"])
        for planned_unit in planner.plan([original]).units:
            store.save_state(
                record_unit_success(
                    None,
                    unit_id=planned_unit.unit.unit_id,
                    completed_sources=frozenset(JobSourceName),
                    failed_sources=frozenset(),
                    completed_at=BASE_TIME,
                )
            )

        planner.plan([make_profile(["Python"])])

        assert all(not store.is_retired(state.unit_id) for state in store.list_states())

    def test_retirement_sweep_is_idempotent(self) -> None:
        """Running the sweep twice must not change the outcome."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        original = make_profile(["Python", "Django"])
        for planned_unit in planner.plan([original]).units:
            store.save_state(
                record_unit_success(
                    None,
                    unit_id=planned_unit.unit.unit_id,
                    completed_sources=frozenset(JobSourceName),
                    failed_sources=frozenset(),
                    completed_at=BASE_TIME,
                )
            )

        remaining = [make_profile(["Python"])]
        planner.synchronize_retirements(remaining)
        first_pass = [
            s.unit_id for s in store.list_states() if store.is_retired(s.unit_id)
        ]
        planner.synchronize_retirements(remaining)
        second_pass = [
            s.unit_id for s in store.list_states() if store.is_retired(s.unit_id)
        ]

        assert first_pass == second_pass
        assert len(second_pass) == 1

    def test_an_inactive_profile_keeps_its_units_alive(self) -> None:
        """Pausing a profile must not discard the history of its keywords."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        profile = make_profile(["Python"])
        unit = planner.plan([profile]).units[0].unit
        store.save_state(
            record_unit_success(
                None,
                unit_id=unit.unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        paused = make_profile(["Python"], active=False)
        planner.synchronize_retirements([paused])
        plan = planner.plan([paused])

        assert plan.units == ()
        assert store.is_retired(unit.unit_id) is False

        clock.advance(hours=2)
        resumed_plan = planner.plan([make_profile(["Python"])])

        assert resumed_plan.units[0].mode is CollectionMode.INCREMENTAL

    def test_retirement_considers_every_profile_not_just_the_planned_one(self) -> None:
        """Collecting one profile must not retire another profile's units."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        first = make_profile(["Python"], name="First")
        second = make_profile(["Django"], name="Second")

        for planned_unit in planner.plan([first, second]).units:
            store.save_state(
                record_unit_success(
                    None,
                    unit_id=planned_unit.unit.unit_id,
                    completed_sources=frozenset(JobSourceName),
                    failed_sources=frozenset(),
                    completed_at=BASE_TIME,
                )
            )

        planner.synchronize_retirements([first, second])
        plan = planner.plan([first])

        assert [unit.unit.search_term for unit in plan.units] == ["Python"]
        assert all(not store.is_retired(state.unit_id) for state in store.list_states())

    def test_a_unit_shared_by_two_profiles_survives_one_removal(self) -> None:
        """A unit stays alive while any profile still references it."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        shared = make_profile(["Python"], name="Shared")
        duplicate = make_profile(["Python"], name="Duplicate")

        unit = planner.plan([shared]).units[0].unit
        store.save_state(
            record_unit_success(
                None,
                unit_id=unit.unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        planner.synchronize_retirements([duplicate])

        assert store.is_retired(unit.unit_id) is False

    def test_that_same_unit_is_retired_when_both_profiles_drop_it(self) -> None:
        """No profile at all means the unit is retired."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        profile = make_profile(["Python"])
        unit = planner.plan([profile]).units[0].unit
        store.save_state(
            record_unit_success(
                None,
                unit_id=unit.unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        planner.synchronize_retirements([])

        assert store.is_retired(unit.unit_id) is True

    def test_a_successful_bootstrap_clears_the_retirement_marker(self) -> None:
        """Re-adding a keyword must end with a live, unretired unit."""

        clock = MutableClock(BASE_TIME)
        state_store = InMemoryCollectionStateStore()
        profile = make_profile(["Python"])
        unit = CollectionPlanner(state_store, clock=clock).plan([profile]).units[0].unit
        state_store.retire_unit(unit.unit_id)

        source = RecordingSource(JobSourceName.LINKEDIN, completed_with())
        service = PlannedCollectionService(
            collectors=(source,), state_store=state_store, clock=clock
        )
        plan = CollectionPlanner(state_store, clock=clock).plan([profile])
        service.execute(plan)

        assert plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert state_store.is_retired(unit.unit_id) is False

    def test_inactive_profile_is_skipped(self) -> None:
        """An inactive profile must not be collected."""

        clock = MutableClock(BASE_TIME)
        planner, _ = self.make_planner(clock)

        plan = planner.plan([make_profile(["Python"], active=False)])

        assert plan.units == ()

    def test_identical_units_across_profiles_are_planned_once(self) -> None:
        """The same query in two profiles must be crawled once."""

        clock = MutableClock(BASE_TIME)
        planner, _ = self.make_planner(clock)

        plan = planner.plan(
            [
                make_profile(["Python"], name="First"),
                make_profile(["Python"], name="Second"),
            ]
        )

        assert len(plan.units) == 1

    def test_duplicate_keyword_groups_in_one_profile_are_planned_once(self) -> None:
        """The same keyword twice in one profile must be crawled once."""

        clock = MutableClock(BASE_TIME)
        planner, _ = self.make_planner(clock)

        plan = planner.plan([make_profile(["Python", "Python"])])

        assert len(plan.units) == 1

    def test_a_removed_keyword_is_no_longer_planned(self) -> None:
        """Only the remaining keyword groups belong in the plan."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        original = make_profile(["Python", "Django"])
        for planned_unit in planner.plan([original]).units:
            store.save_state(
                record_unit_success(
                    None,
                    unit_id=planned_unit.unit.unit_id,
                    completed_sources=frozenset(JobSourceName),
                    failed_sources=frozenset(),
                    completed_at=BASE_TIME,
                )
            )

        plan = planner.plan([make_profile(["Python"])])

        assert [unit.unit.search_term for unit in plan.units] == ["Python"]

    def test_editing_a_keyword_creates_a_new_bootstrap_unit(self) -> None:
        """An edited keyword is a different query and must refetch."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        original = make_profile(["Python, Backend"])
        original_unit = planner.plan([original]).units[0]
        store.save_state(
            record_unit_success(
                None,
                unit_id=original_unit.unit.unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        plan = planner.plan([make_profile(["Python, Backend, Django"])])

        assert plan.units[0].unit.unit_id != original_unit.unit.unit_id
        assert plan.units[0].mode is CollectionMode.BOOTSTRAP

    def test_changing_the_location_creates_a_new_bootstrap_unit(self) -> None:
        """A new market is a new set of postings."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        original = make_profile(["Python"], location="Bengaluru")
        original_unit = planner.plan([original]).units[0]
        store.save_state(
            record_unit_success(
                None,
                unit_id=original_unit.unit.unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        plan = planner.plan([make_profile(["Python"], location="Mumbai")])

        assert plan.units[0].unit.unit_id != original_unit.unit.unit_id
        assert plan.units[0].mode is CollectionMode.BOOTSTRAP

    def test_empty_profiles_produce_an_empty_plan(self) -> None:
        """No profile means no work."""

        clock = MutableClock(BASE_TIME)
        planner, _ = self.make_planner(clock)

        plan = planner.plan([])

        assert plan.units == ()
        assert plan.bootstrap_units == ()
        assert plan.incremental_units == ()

    def test_plan_order_is_deterministic_regardless_of_profile_order(self) -> None:
        """The same profiles must always produce the same work order."""

        clock = MutableClock(BASE_TIME)
        planner, _ = self.make_planner(clock)
        profiles = [
            make_profile(["Python"], name="A"),
            make_profile(["Django"], name="B"),
            make_profile(["React"], name="C"),
        ]

        forward = [unit.unit.unit_id for unit in planner.plan(profiles).units]
        backward = [
            unit.unit.unit_id for unit in planner.plan(list(reversed(profiles))).units
        ]

        assert forward == backward == sorted(forward)

    def test_plan_timestamps_are_utc_and_the_plan_is_immutable(self) -> None:
        """The plan anchors the window arithmetic and must not be mutated."""

        clock = MutableClock(BASE_TIME)
        planner, _ = self.make_planner(clock)

        plan = planner.plan([make_profile(["Python"])])

        assert plan.planned_at == BASE_TIME
        assert plan.planned_at.tzinfo is UTC
        with pytest.raises(ValidationError):
            plan.units = ()

    def test_bootstrap_and_incremental_helpers_split_the_units(self) -> None:
        """The helpers must partition the plan without losing units."""

        clock = MutableClock(BASE_TIME)
        planner, store = self.make_planner(clock)
        first_plan = planner.plan([make_profile(["Python"])])
        store.save_state(
            record_unit_success(
                None,
                unit_id=first_plan.units[0].unit.unit_id,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=BASE_TIME,
            )
        )

        plan = planner.plan([make_profile(["Python", "Django"])])

        assert len(plan.incremental_units) == 1
        assert len(plan.bootstrap_units) == 1
        assert plan.bootstrap_units[0].unit.search_term == "Django"


# ── Progress records ──────────────────────────────────────────────────────────


class TestCollectionProgress:
    """The progress records that drive the per-source retry rule."""

    def test_success_records_the_completed_sources(self) -> None:
        """A successful source must be remembered so it is not repeated."""

        state = record_unit_success(
            None,
            unit_id="a" * 64,
            completed_sources=frozenset({JobSourceName.LINKEDIN}),
            failed_sources=frozenset(),
            completed_at=BASE_TIME,
        )

        assert state.completed_sources == frozenset({JobSourceName.LINKEDIN})
        assert state.last_collected_at == BASE_TIME
        assert state.consecutive_failures == 0

    def test_success_merges_with_previously_completed_sources(self) -> None:
        """Sources that succeeded earlier must stay completed."""

        first = record_unit_success(
            None,
            unit_id="a" * 64,
            completed_sources=frozenset({JobSourceName.LINKEDIN}),
            failed_sources=frozenset(),
            completed_at=BASE_TIME,
        )

        second = record_unit_success(
            first,
            unit_id="a" * 64,
            completed_sources=frozenset({JobSourceName.INDEED}),
            failed_sources=frozenset(),
            completed_at=BASE_TIME + timedelta(hours=2),
        )

        assert second.completed_sources == frozenset(
            {JobSourceName.LINKEDIN, JobSourceName.INDEED}
        )
        assert second.last_collected_at == BASE_TIME + timedelta(hours=2)

    def test_success_removes_the_completed_source_from_pending(self) -> None:
        """A source that succeeded must no longer owe the full window."""

        pending = SearchUnitState(
            unit_id="a" * 64,
            pending_sources=frozenset({JobSourceName.LINKEDIN}),
        )

        state = record_unit_success(
            pending,
            unit_id="a" * 64,
            completed_sources=frozenset({JobSourceName.LINKEDIN}),
            failed_sources=frozenset(),
            completed_at=BASE_TIME,
        )

        assert state.pending_sources == frozenset()

    def test_failure_preserves_the_watermark_and_counts_the_failure(self) -> None:
        """A run where nothing succeeded must not advance the window."""

        succeeded = record_unit_success(
            None,
            unit_id="a" * 64,
            completed_sources=frozenset({JobSourceName.LINKEDIN}),
            failed_sources=frozenset(),
            completed_at=BASE_TIME,
        )

        state = record_unit_failure(succeeded, unit_id="a" * 64)

        assert state.last_collected_at == BASE_TIME
        assert state.consecutive_failures == 1
        assert state.completed_sources == frozenset({JobSourceName.LINKEDIN})

    def test_repeated_failures_keep_counting(self) -> None:
        """The counter must show how long a unit has been failing."""

        first = record_unit_failure(None, unit_id="a" * 64)
        second = record_unit_failure(first, unit_id="a" * 64)

        assert second.consecutive_failures == 2

    def test_bootstrap_is_stamped_only_when_no_source_is_pending(self) -> None:
        """The bootstrap timestamp is the proof that the history is complete."""

        pending = SearchUnitState(
            unit_id="a" * 64,
            completed_sources=frozenset({JobSourceName.LINKEDIN}),
            pending_sources=frozenset({JobSourceName.INDEED}),
        )

        with pytest.raises(ValueError):
            mark_unit_bootstrapped(pending, bootstrapped_at=BASE_TIME)

        complete = mark_unit_bootstrapped(
            SearchUnitState(
                unit_id="a" * 64,
                completed_sources=frozenset(JobSourceName),
            ),
            bootstrapped_at=BASE_TIME,
        )
        assert complete.bootstrapped_at == BASE_TIME
        assert complete.has_bootstrapped is True

    def test_store_round_trips_and_lists_in_deterministic_order(self) -> None:
        """The store must return progress in a stable order."""

        store = InMemoryCollectionStateStore()
        later = SearchUnitState(
            unit_id="b" * 64,
            bootstrapped_at=BASE_TIME,
            last_collected_at=BASE_TIME,
        )
        earlier = SearchUnitState(unit_id="a" * 64, consecutive_failures=1)

        store.save_state(later)
        store.save_state(earlier)

        assert store.get_state("a" * 64) == earlier
        assert [state.unit_id for state in store.list_states()] == [
            "a" * 64,
            "b" * 64,
        ]

    def test_store_tracks_retirement_and_can_clear_it(self) -> None:
        """Retirement must be recorded and reversible."""

        store = InMemoryCollectionStateStore()

        assert store.is_retired("a" * 64) is False
        store.retire_unit("a" * 64)
        assert store.is_retired("a" * 64) is True
        store.clear_retirement("a" * 64)
        assert store.is_retired("a" * 64) is False

    def test_store_clear_removes_progress_and_retirement(self) -> None:
        """A reset must leave no trace of the previous state."""

        store = InMemoryCollectionStateStore()
        store.save_state(record_unit_failure(None, unit_id="a" * 64))
        store.retire_unit("b" * 64)

        store.clear()

        assert store.get_state("a" * 64) is None
        assert store.is_retired("b" * 64) is False
        assert store.list_states() == ()

    def test_naive_timestamps_are_rejected(self) -> None:
        """A naive timestamp silently corrupts the window arithmetic."""

        with pytest.raises(ValueError):
            SearchUnitState(unit_id="a" * 64, bootstrapped_at=datetime(2026, 1, 1))
        with pytest.raises(ValueError):
            record_unit_success(
                None,
                unit_id="a" * 64,
                completed_sources=frozenset(JobSourceName),
                failed_sources=frozenset(),
                completed_at=datetime(2026, 1, 1),
            )


# ── Execution ─────────────────────────────────────────────────────────────────


class TestPlannedCollectionService:
    """The execution rules that combine source outcomes with the progress."""

    def make_service(
        self,
        clock: MutableClock,
        collectors: Sequence[JobSource],
        store: InMemoryCollectionStateStore | None = None,
    ) -> tuple[PlannedCollectionService, InMemoryCollectionStateStore]:
        """Build an executor with a controllable clock."""

        state_store = store or InMemoryCollectionStateStore()
        return (
            PlannedCollectionService(
                collectors=collectors,
                state_store=state_store,
                clock=clock,
            ),
            state_store,
        )

    def test_execute_runs_every_unit_with_the_planned_window(self) -> None:
        """Each planned unit must be sent with its own window."""

        clock = MutableClock(BASE_TIME)
        source = RecordingSource(JobSourceName.LINKEDIN, completed_with())
        service, _ = self.make_service(clock, (source,))
        plan = CollectionPlanner(InMemoryCollectionStateStore(), clock=clock).plan(
            [make_profile(["Python", "Django"])]
        )

        service.execute(plan, results_wanted=7)

        assert len(source.requests) == 2
        assert {request.role for request in source.requests} == {"Python", "Django"}
        assert {request.hours_old for request in source.requests} == {BOOTSTRAP_HOURS}
        assert {request.results_wanted for request in source.requests} == {7}

    def test_execute_marks_the_unit_bootstrapped_when_all_sources_complete(
        self,
    ) -> None:
        """A complete full-window crawl must be recorded as such."""

        clock = MutableClock(BASE_TIME)
        source = RecordingSource(JobSourceName.LINKEDIN, completed_with())
        service, store = self.make_service(clock, (source,))
        plan = CollectionPlanner(InMemoryCollectionStateStore(), clock=clock).plan(
            [make_profile(["Python"])]
        )

        service.execute(plan)

        state = store.get_state(plan.units[0].unit.unit_id)
        assert state is not None
        assert state.bootstrapped_at == BASE_TIME
        assert state.last_collected_at == BASE_TIME
        assert state.has_bootstrapped is True

    def test_a_failed_source_stays_pending_and_is_retried_alone(self) -> None:
        """A source that failed its full-window crawl must be retried."""

        clock = MutableClock(BASE_TIME)
        linkedin = RecordingSource(JobSourceName.LINKEDIN, completed_with())
        indeed = RecordingSource(JobSourceName.INDEED, failing_source())
        naukri = RecordingSource(JobSourceName.NAUKRI, completed_with())
        service, store = self.make_service(clock, (linkedin, indeed, naukri))
        store_ref = store
        plan = CollectionPlanner(store_ref, clock=clock).plan(
            [make_profile(["Python"])]
        )

        first_result = service.execute(plan)

        outcome = first_result.unit_outcomes[0]
        assert outcome.status is UnitOutcomeStatus.PARTIAL
        assert outcome.completed_sources == frozenset(
            {JobSourceName.LINKEDIN, JobSourceName.NAUKRI}
        )
        assert outcome.failed_sources == frozenset({JobSourceName.INDEED})
        state = store_ref.get_state(plan.units[0].unit.unit_id)
        assert state is not None
        assert state.has_bootstrapped is False
        assert state.pending_sources == frozenset({JobSourceName.INDEED})

        second_plan = CollectionPlanner(store_ref, clock=clock).plan(
            [make_profile(["Python"])]
        )
        assert second_plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert second_plan.units[0].sources_to_collect == frozenset(
            {JobSourceName.INDEED}
        )

        service.execute(second_plan)

        assert len(indeed.requests) == 2
        assert len(linkedin.requests) == 1
        assert len(naukri.requests) == 1

    def test_all_sources_failing_does_not_advance_the_state(self) -> None:
        """When nothing succeeds, the window must not move."""

        clock = MutableClock(BASE_TIME)
        source = RecordingSource(JobSourceName.LINKEDIN, failing_source())
        service, store = self.make_service(clock, (source,))
        plan = CollectionPlanner(InMemoryCollectionStateStore(), clock=clock).plan(
            [make_profile(["Python"])]
        )

        result = service.execute(plan)

        assert result.unit_outcomes[0].status is UnitOutcomeStatus.FAILED
        state = store.get_state(plan.units[0].unit.unit_id)
        assert state is not None
        assert state.bootstrapped_at is None
        assert state.last_collected_at is None
        assert state.consecutive_failures == 1

    def test_a_partial_source_still_counts_as_completed(self) -> None:
        """A source that returned usable jobs must not be retried."""

        clock = MutableClock(BASE_TIME)
        partial = RecordingSource(
            JobSourceName.LINKEDIN, partial_source((make_discovered_job(),))
        )
        service, store = self.make_service(clock, (partial,))
        plan = CollectionPlanner(InMemoryCollectionStateStore(), clock=clock).plan(
            [make_profile(["Python"])]
        )

        result = service.execute(plan)

        assert result.unit_outcomes[0].status is UnitOutcomeStatus.PARTIAL
        state = store.get_state(plan.units[0].unit.unit_id)
        assert state is not None
        assert state.has_bootstrapped is True

    def test_a_failed_unit_does_not_stop_the_later_units(self) -> None:
        """One unit's failure must not cancel the rest of the cycle."""

        clock = MutableClock(BASE_TIME)

        def responder(request: JobSearchRequest) -> JobCollectionResult:
            if request.role == "Broken":
                raise RuntimeError("blocked")
            return JobCollectionResult(jobs=(make_discovered_job(),))

        source = RecordingSource(JobSourceName.LINKEDIN, responder)
        service, store = self.make_service(clock, (source,))
        plan = CollectionPlanner(InMemoryCollectionStateStore(), clock=clock).plan(
            [make_profile(["Broken", "Python"])]
        )

        result = service.execute(plan)

        by_term = {
            outcome.unit.search_term: outcome for outcome in result.unit_outcomes
        }
        assert by_term["Broken"].status is UnitOutcomeStatus.FAILED
        assert by_term["Python"].status is UnitOutcomeStatus.COMPLETED
        broken_state = store.get_state(by_term["Broken"].unit.unit_id)
        python_state = store.get_state(by_term["Python"].unit.unit_id)
        assert broken_state is not None
        assert python_state is not None
        assert broken_state.consecutive_failures == 1
        assert python_state.bootstrapped_at == BASE_TIME

    def test_jobs_are_deduplicated_across_units(self) -> None:
        """Two units may return the same posting."""

        clock = MutableClock(BASE_TIME)
        shared_job = make_discovered_job()
        source = RecordingSource(
            JobSourceName.LINKEDIN,
            lambda request: JobCollectionResult(jobs=(shared_job,)),
        )
        service, _ = self.make_service(clock, (source,))
        plan = CollectionPlanner(InMemoryCollectionStateStore(), clock=clock).plan(
            [make_profile(["Python", "Django"])]
        )

        result = service.execute(plan)

        assert result.total_raw == 2
        assert len(result.jobs) == 1
        assert result.duplicate_count == 1

    def test_different_jobs_from_different_units_are_both_kept(self) -> None:
        """Distinct postings from distinct units are all kept."""

        clock = MutableClock(BASE_TIME)
        first_job = make_discovered_job(
            job_link="https://www.linkedin.com/jobs/view/111"
        )
        second_job = make_discovered_job(
            job_link="https://www.linkedin.com/jobs/view/222"
        )

        def respond(request: JobSearchRequest) -> JobCollectionResult:
            job = first_job if request.role == "Python" else second_job
            return JobCollectionResult(jobs=(job,))

        source = RecordingSource(JobSourceName.LINKEDIN, respond)
        service, _ = self.make_service(clock, (source,))
        plan = CollectionPlanner(InMemoryCollectionStateStore(), clock=clock).plan(
            [make_profile(["Python", "Django"])]
        )

        result = service.execute(plan)

        assert len(result.jobs) == 2

    def test_an_empty_plan_executes_nothing(self) -> None:
        """No units means no requests."""

        clock = MutableClock(BASE_TIME)
        source = RecordingSource(JobSourceName.LINKEDIN, completed_with())
        service, _ = self.make_service(clock, (source,))

        result = service.execute(
            CollectionPlanner(InMemoryCollectionStateStore(), clock=clock).plan([])
        )

        assert source.requests == []
        assert result.jobs == ()
        assert result.total_raw == 0

    def test_execute_uses_the_unit_country_code(self) -> None:
        """The request must carry the unit's market."""

        clock = MutableClock(BASE_TIME)
        source = RecordingSource(JobSourceName.LINKEDIN, completed_with())
        service, _ = self.make_service(clock, (source,))
        plan = CollectionPlanner(InMemoryCollectionStateStore(), clock=clock).plan(
            [make_profile(["Python"], country_code="usa")]
        )

        service.execute(plan)

        assert source.requests[0].country_code == "usa"


# ── API endpoints ─────────────────────────────────────────────────────────────


@pytest.fixture
def api_harness() -> tuple[TestClient, RecordingSource, InMemoryCollectionStateStore]:
    """Build an API client with a fresh profile service and progress store."""

    state_store = InMemoryCollectionStateStore()
    source = RecordingSource(
        JobSourceName.LINKEDIN, completed_with((make_discovered_job(),))
    )
    client = TestClient(
        create_app(
            service=SearchProfileService(),
            collection_state_store=state_store,
            collectors=(source,),
        )
    )
    return client, source, state_store


def create_profile(client: TestClient, **overrides: Any) -> str:
    """Create a search profile through the API."""

    payload: dict[str, Any] = {
        "name": "Backend Python",
        "keywords_list": [{"keywords": "Python, Backend"}],
        "location": "Bengaluru",
        "country_code": "india",
        "active": True,
    }
    payload.update(overrides)
    response = client.post("/api/search-profiles", json=payload)
    assert response.status_code == 201
    return str(response.json()["profile_id"])


def test_plan_endpoint_returns_bootstrap_for_a_new_profile(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """The preview must show a full-window plan before any collection."""

    client, source, _ = api_harness
    create_profile(
        client,
        keywords_list=[{"keywords": "Python"}, {"keywords": "Django"}],
    )

    response = client.post("/api/collect/plan")

    assert response.status_code == 200
    units = response.json()["units"]
    assert len(units) == 2
    assert {unit["mode"] for unit in units} == {"bootstrap"}
    assert {unit["hours_old"] for unit in units} == {BOOTSTRAP_HOURS}
    assert all(unit["bootstrapped_at"] is None for unit in units)
    assert source.requests == []


def test_collect_endpoint_bootstraps_then_runs_incrementally(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """The first run fetches the full window and later runs fetch the gap."""

    client, source, _ = api_harness
    profile_id = create_profile(client)

    first = client.post(f"/api/collect/{profile_id}")
    assert first.status_code == 200
    first_unit = first.json()["units"][0]
    assert first_unit["mode"] == "bootstrap"
    assert first_unit["hours_old"] == BOOTSTRAP_HOURS
    assert first_unit["bootstrapped_at"] is not None

    second = client.post(f"/api/collect/{profile_id}")
    assert second.status_code == 200
    second_unit = second.json()["units"][0]
    assert second_unit["mode"] == "incremental"
    assert 2 <= second_unit["hours_old"] <= BOOTSTRAP_HOURS
    assert second_unit["bootstrapped_at"] == first_unit["bootstrapped_at"]
    assert len(source.requests) == 2


def test_collect_endpoint_returns_jobs_and_source_summaries(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """The response must carry the jobs and the per-source outcomes."""

    client, _, _ = api_harness
    profile_id = create_profile(client)

    response = client.post(f"/api/collect/{profile_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["unique_jobs_found"] == 1
    assert len(data["jobs"]) == 1
    assert len(data["source_summaries"]) == 1
    assert data["units"][0]["status"] == "completed"


def test_collect_endpoint_returns_404_for_an_unknown_profile(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """An unknown profile must not trigger a crawl."""

    client, source, _ = api_harness

    response = client.post(f"/api/collect/{uuid4()}")

    assert response.status_code == 404
    assert source.requests == []


def test_collect_endpoint_rejects_an_inactive_profile_without_scraping(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """An inactive profile must not be collected."""

    client, source, _ = api_harness
    profile_id = create_profile(client, active=False)

    response = client.post(f"/api/collect/{profile_id}")

    assert response.status_code == 409
    assert source.requests == []


def test_plan_endpoint_skips_inactive_profiles(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """Only active profiles contribute to the plan."""

    client, _, _ = api_harness
    create_profile(client, keywords_list=[{"keywords": "Python"}], active=False)
    create_profile(
        client,
        name="Active",
        keywords_list=[{"keywords": "Django"}],
        active=True,
    )

    response = client.post("/api/collect/plan")

    assert response.status_code == 200
    assert [unit["search_term"] for unit in response.json()["units"]] == ["Django"]


def test_adding_a_keyword_group_through_the_api_bootstraps_only_the_new_group(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """The update path that a real client uses must add a bootstrap unit."""

    client, source, _ = api_harness
    profile_id = create_profile(client, keywords_list=[{"keywords": "Python"}])
    client.post(f"/api/collect/{profile_id}")
    assert len(source.requests) == 1

    update = client.put(
        f"/api/search-profiles/{profile_id}",
        json={
            "name": "Backend Python",
            "keywords_list": [{"keywords": "Python"}, {"keywords": "Django"}],
            "location": "Bengaluru",
            "country_code": "india",
            "active": True,
        },
    )
    assert update.status_code == 200

    plan = client.post("/api/collect/plan").json()["units"]
    by_term = {unit["search_term"]: unit for unit in plan}

    assert by_term["Python"]["mode"] == "incremental"
    assert by_term["Django"]["mode"] == "bootstrap"
    assert by_term["Django"]["hours_old"] == BOOTSTRAP_HOURS
    assert by_term["Django"]["sources_to_collect"] == [
        "indeed",
        "linkedin",
        "naukri",
    ]


def test_removing_and_re_adding_a_keyword_group_bootstraps_it_again(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """A retired unit must return to bootstrap when the keyword comes back."""

    client, _source, _ = api_harness
    profile_id = create_profile(
        client,
        keywords_list=[{"keywords": "Python"}, {"keywords": "Django"}],
    )
    client.post(f"/api/collect/{profile_id}")

    base_payload = {
        "name": "Backend Python",
        "location": "Bengaluru",
        "country_code": "india",
        "active": True,
    }
    without_django = {**base_payload, "keywords_list": [{"keywords": "Python"}]}
    with_django = {
        **base_payload,
        "keywords_list": [{"keywords": "Python"}, {"keywords": "Django"}],
    }

    client.put(f"/api/search-profiles/{profile_id}", json=without_django)
    absent_plan = client.post("/api/collect/plan").json()["units"]
    assert [unit["search_term"] for unit in absent_plan] == ["Python"]

    client.put(f"/api/search-profiles/{profile_id}", json=with_django)
    restored_plan = client.post("/api/collect/plan").json()["units"]
    by_term = {unit["search_term"]: unit for unit in restored_plan}

    assert by_term["Django"]["mode"] == "bootstrap"
    assert by_term["Django"]["hours_old"] == BOOTSTRAP_HOURS


# ── Source failure matrix ─────────────────────────────────────────────────────


def switchable_source(
    source_name: JobSourceName,
    failing_boards: set[JobSourceName],
) -> RecordingSource:
    """Build a source that fails while its name is in the failing set."""

    def responder(request: JobSearchRequest) -> JobCollectionResult:
        if source_name in failing_boards:
            raise RuntimeError("board unavailable")
        return JobCollectionResult(jobs=(make_discovered_job(),))

    return RecordingSource(source_name, responder)


def build_three_board_service(
    clock: MutableClock,
    failing_boards: set[JobSourceName],
) -> tuple[
    PlannedCollectionService,
    InMemoryCollectionStateStore,
    dict[JobSourceName, RecordingSource],
]:
    """Compose the three approved boards over one shared progress store."""

    sources = {name: switchable_source(name, failing_boards) for name in JobSourceName}
    state_store = InMemoryCollectionStateStore()
    service = PlannedCollectionService(
        collectors=tuple(sources[name] for name in JobSourceName),
        state_store=state_store,
        clock=clock,
    )
    return service, state_store, sources


def run_cycle(
    clock: MutableClock,
    state_store: InMemoryCollectionStateStore,
    service: PlannedCollectionService,
    profile: SearchProfile,
) -> tuple[CollectionPlan, PlannedCollectionResult]:
    """Plan and execute one collection cycle for a single profile."""

    planner = CollectionPlanner(state_store, clock=clock)
    plan = planner.plan((profile,))
    return plan, service.execute(plan)


class TestSourceFailureMatrix:
    """The agreed retry rules for one, two, and three failing boards."""

    def test_one_board_failing_leaves_the_unit_partially_bootstrapped(self) -> None:
        """Two successes must be banked while the third stays owed."""

        clock = MutableClock(BASE_TIME)
        failing = {JobSourceName.LINKEDIN}
        service, store, _sources = build_three_board_service(clock, failing)

        plan, result = run_cycle(clock, store, service, make_profile(["Python"]))

        outcome = result.unit_outcomes[0]
        state = store.get_state(plan.units[0].unit.unit_id)

        assert outcome.status is UnitOutcomeStatus.PARTIAL
        assert outcome.completed_sources == frozenset(
            {JobSourceName.INDEED, JobSourceName.NAUKRI}
        )
        assert outcome.failed_sources == frozenset({JobSourceName.LINKEDIN})
        assert state is not None
        assert state.pending_sources == frozenset({JobSourceName.LINKEDIN})
        assert state.bootstrapped_at is None
        assert state.has_bootstrapped is False

    def test_two_boards_failing_retry_only_those_two(self) -> None:
        """Only the boards that owe the window may be crawled again."""

        clock = MutableClock(BASE_TIME)
        failing = {JobSourceName.LINKEDIN, JobSourceName.INDEED}
        service, store, sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        plan, result = run_cycle(clock, store, service, profile)
        state = store.get_state(plan.units[0].unit.unit_id)

        assert result.unit_outcomes[0].status is UnitOutcomeStatus.PARTIAL
        assert state is not None
        assert state.pending_sources == failing
        assert state.completed_sources == frozenset({JobSourceName.NAUKRI})

        next_plan = CollectionPlanner(store, clock=clock).plan((profile,))

        assert next_plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert next_plan.units[0].hours_old == BOOTSTRAP_HOURS
        assert next_plan.units[0].sources_to_collect == failing

        service.execute(next_plan)

        assert len(sources[JobSourceName.LINKEDIN].requests) == 2
        assert len(sources[JobSourceName.INDEED].requests) == 2
        assert len(sources[JobSourceName.NAUKRI].requests) == 1

    def test_three_boards_failing_retries_the_whole_window(self) -> None:
        """When nothing lands, nothing may be banked and all three retry."""

        clock = MutableClock(BASE_TIME)
        failing = set(JobSourceName)
        service, store, _sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        plan, result = run_cycle(clock, store, service, profile)
        state = store.get_state(plan.units[0].unit.unit_id)

        assert result.unit_outcomes[0].status is UnitOutcomeStatus.FAILED
        assert state is not None
        assert state.bootstrapped_at is None
        assert state.has_bootstrapped is False
        assert state.last_collected_at is None
        assert state.pending_sources == frozenset()
        assert state.consecutive_failures == 1

        next_plan = CollectionPlanner(store, clock=clock).plan((profile,))

        assert next_plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert next_plan.units[0].sources_to_collect == frozenset(JobSourceName)

    def test_a_partial_bootstrap_finishes_after_the_failing_board_recovers(
        self,
    ) -> None:
        """The unit must become incremental only once every board delivered."""

        clock = MutableClock(BASE_TIME)
        failing = {JobSourceName.INDEED}
        service, store, _sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        run_cycle(clock, store, service, profile)
        failing.clear()
        clock.advance(hours=1)

        recovery_plan, _result = run_cycle(clock, store, service, profile)
        state = store.get_state(recovery_plan.units[0].unit.unit_id)

        assert recovery_plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert recovery_plan.units[0].sources_to_collect == frozenset(
            {JobSourceName.INDEED}
        )
        assert state is not None
        assert state.pending_sources == frozenset()
        assert state.bootstrapped_at is not None
        assert state.has_bootstrapped is True

        clock.advance(hours=2)
        settled_plan = CollectionPlanner(store, clock=clock).plan((profile,))

        assert settled_plan.units[0].mode is CollectionMode.INCREMENTAL

    def test_the_pending_set_shrinks_one_board_at_a_time(self) -> None:
        """Each successful retry must remove exactly its own board."""

        clock = MutableClock(BASE_TIME)
        failing = {JobSourceName.LINKEDIN, JobSourceName.INDEED}
        service, store, _sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        run_cycle(clock, store, service, profile)

        failing.discard(JobSourceName.LINKEDIN)
        run_cycle(clock, store, service, profile)
        unit_id = (
            CollectionPlanner(store, clock=clock).plan((profile,)).units[0].unit.unit_id
        )
        state = store.get_state(unit_id)

        assert state is not None
        assert state.pending_sources == frozenset({JobSourceName.INDEED})

        failing.clear()
        _final_plan, _final_result = run_cycle(clock, store, service, profile)
        final_state = store.get_state(unit_id)

        assert final_state is not None
        assert final_state.pending_sources == frozenset()
        assert final_state.has_bootstrapped is True

    def test_repeated_total_failures_keep_counting(self) -> None:
        """A unit that keeps failing must show how long it has been failing."""

        clock = MutableClock(BASE_TIME)
        failing = set(JobSourceName)
        service, store, _sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        plan, _result = run_cycle(clock, store, service, profile)
        unit_id = plan.units[0].unit.unit_id
        clock.advance(hours=2)
        run_cycle(clock, store, service, profile)

        state = store.get_state(unit_id)

        assert state is not None
        assert state.consecutive_failures == 2
        assert state.last_collected_at is None

    def test_re_adding_a_partially_bootstrapped_unit_rebuilds_every_board(
        self,
    ) -> None:
        """A re-added keyword must not inherit half a history from before."""

        clock = MutableClock(BASE_TIME)
        failing = {JobSourceName.INDEED}
        service, store, sources = build_three_board_service(clock, failing)
        planner = CollectionPlanner(store, clock=clock)
        profile = make_profile(["Python"])

        planner.synchronize_retirements((profile,))
        service.execute(planner.plan((profile,)))
        clock.advance(hours=2)

        removed = make_profile(["Django"])
        planner.synchronize_retirements((removed,))
        planner.plan((removed,))
        assert store.is_retired(planner.plan((profile,)).units[0].unit.unit_id) is True

        failing.clear()
        restored_plan = planner.plan((profile,))

        assert restored_plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert restored_plan.units[0].sources_to_collect == frozenset(JobSourceName)

        service.execute(restored_plan)

        unit_id = restored_plan.units[0].unit.unit_id
        state = store.get_state(unit_id)
        assert state is not None
        assert state.completed_sources == frozenset(JobSourceName)
        assert state.pending_sources == frozenset()
        assert state.has_bootstrapped is True
        assert store.is_retired(unit_id) is False
        assert all(len(source.requests) == 2 for source in sources.values())

    def test_a_failed_board_on_an_incremental_run_does_not_force_a_bootstrap(
        self,
    ) -> None:
        """A two-hour gap must never cost a fifteen-day re-crawl."""

        clock = MutableClock(BASE_TIME)
        failing: set[JobSourceName] = set()
        service, store, _sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        run_cycle(clock, store, service, profile)
        clock.advance(hours=2)
        failing.add(JobSourceName.LINKEDIN)

        incremental_plan, incremental_result = run_cycle(clock, store, service, profile)
        unit_id = incremental_plan.units[0].unit.unit_id
        state = store.get_state(unit_id)

        assert incremental_plan.units[0].mode is CollectionMode.INCREMENTAL
        assert incremental_result.unit_outcomes[0].status is UnitOutcomeStatus.PARTIAL
        assert state is not None
        assert state.pending_sources == frozenset()
        assert state.has_bootstrapped is True

        next_plan = CollectionPlanner(store, clock=clock).plan((profile,))

        assert next_plan.units[0].mode is CollectionMode.INCREMENTAL
        assert next_plan.units[0].sources_to_collect == frozenset(JobSourceName)
        assert next_plan.units[0].hours_old < BOOTSTRAP_HOURS

    def test_all_boards_failing_an_incremental_run_keeps_the_watermark(
        self,
    ) -> None:
        """A missed cycle must widen the next window instead of skipping it."""

        clock = MutableClock(BASE_TIME)
        failing: set[JobSourceName] = set()
        service, store, _sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        bootstrap_plan, _result = run_cycle(clock, store, service, profile)
        unit_id = bootstrap_plan.units[0].unit.unit_id
        bootstrapped_state = store.get_state(unit_id)
        assert bootstrapped_state is not None
        watermark = bootstrapped_state.last_collected_at

        clock.advance(hours=2)
        failing.update(JobSourceName)
        missed_plan, missed_result = run_cycle(clock, store, service, profile)
        state = store.get_state(unit_id)

        assert missed_plan.units[0].mode is CollectionMode.INCREMENTAL
        assert missed_result.unit_outcomes[0].status is UnitOutcomeStatus.FAILED
        assert state is not None
        assert state.last_collected_at == watermark
        assert state.consecutive_failures == 1

        next_plan = CollectionPlanner(store, clock=clock).plan((profile,))

        assert next_plan.units[0].mode is CollectionMode.INCREMENTAL
        assert next_plan.units[0].hours_old == 4


class TestPerBoardWindows:
    """Each board keeps its own last success and its own lookback window."""

    def test_a_failing_board_widens_only_its_own_window(self) -> None:
        """One board that stays down must not widen the healthy boards."""

        clock = MutableClock(BASE_TIME)
        failing: set[JobSourceName] = set()
        service, store, _sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        run_cycle(clock, store, service, profile)
        clock.advance(hours=2)
        failing.add(JobSourceName.LINKEDIN)
        run_cycle(clock, store, service, profile)

        plan = CollectionPlanner(store, clock=clock).plan((profile,))
        windows = plan.units[0].hours_old_by_source

        assert windows[JobSourceName.LINKEDIN] == 4
        assert windows[JobSourceName.INDEED] == 2
        assert windows[JobSourceName.NAUKRI] == 2

    def test_two_misses_in_a_row_still_cover_the_first_missed_slot(self) -> None:
        """The board's own window must reach back over every missed slot."""

        clock = MutableClock(BASE_TIME)
        failing: set[JobSourceName] = set()
        service, store, _sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        run_cycle(clock, store, service, profile)
        clock.advance(hours=2)
        failing.add(JobSourceName.LINKEDIN)
        run_cycle(clock, store, service, profile)
        clock.advance(hours=2)
        run_cycle(clock, store, service, profile)

        plan = CollectionPlanner(store, clock=clock).plan((profile,))
        linkedin_window = plan.units[0].hours_old_by_source[JobSourceName.LINKEDIN]

        assert linkedin_window == 6
        assert linkedin_window >= 4

    def test_each_board_is_crawled_with_its_own_window(self) -> None:
        """The executor must send each board the window the plan chose."""

        clock = MutableClock(BASE_TIME)
        failing: set[JobSourceName] = set()
        service, store, sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        run_cycle(clock, store, service, profile)
        clock.advance(hours=2)
        failing.add(JobSourceName.LINKEDIN)
        run_cycle(clock, store, service, profile)

        next_plan = CollectionPlanner(store, clock=clock).plan((profile,))
        service.execute(next_plan)

        assert sources[JobSourceName.LINKEDIN].requests[-1].hours_old == 4
        assert sources[JobSourceName.INDEED].requests[-1].hours_old == 2
        assert sources[JobSourceName.NAUKRI].requests[-1].hours_old == 2

    def test_a_board_that_never_succeeded_owes_the_full_window(self) -> None:
        """A board with no success of its own cannot use the cheap window."""

        clock = MutableClock(BASE_TIME)
        failing = {JobSourceName.NAUKRI}
        service, store, _sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        run_cycle(clock, store, service, profile)
        clock.advance(hours=2)
        plan = CollectionPlanner(store, clock=clock).plan((profile,))

        assert plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert plan.units[0].hours_old_by_source == {
            JobSourceName.NAUKRI: BOOTSTRAP_HOURS
        }

    def test_a_healthy_board_keeps_its_own_success_time(self) -> None:
        """Each board's success time must advance only when that board ran."""

        clock = MutableClock(BASE_TIME)
        failing: set[JobSourceName] = set()
        service, store, _sources = build_three_board_service(clock, failing)
        profile = make_profile(["Python"])

        plan, _result = run_cycle(clock, store, service, profile)
        unit_id = plan.units[0].unit.unit_id
        clock.advance(hours=2)
        failing.add(JobSourceName.LINKEDIN)
        run_cycle(clock, store, service, profile)

        state = store.get_state(unit_id)

        assert state is not None
        assert state.last_success_by_source[JobSourceName.INDEED] == BASE_TIME + (
            timedelta(hours=2)
        )
        assert state.last_success_by_source[JobSourceName.LINKEDIN] == BASE_TIME


class TestCollectionLifecycle:
    """The keyword-and-location walkthrough, driven end to end."""

    def test_add_remove_readd_and_relocate(self) -> None:
        """Every structural edit must bootstrap only what it invalidated."""

        clock = MutableClock(BASE_TIME)
        failing: set[JobSourceName] = set()
        service, store, _sources = build_three_board_service(clock, failing)
        planner = CollectionPlanner(store, clock=clock)

        def plan_for(*profiles: SearchProfile) -> CollectionPlan:
            """Sweep retirements, then plan the profiles under test."""
            planner.synchronize_retirements(profiles)
            return planner.plan(profiles)

        two_groups = make_profile(["Python", "Django"])

        first_plan = plan_for(two_groups)
        assert {unit.mode for unit in first_plan.units} == {CollectionMode.BOOTSTRAP}
        service.execute(first_plan)
        clock.advance(hours=2)

        four_groups = make_profile(["Python", "Django", "RAG pipelines", "FastAPI"])
        grown_plan = plan_for(four_groups)
        by_term = {unit.unit.search_term: unit for unit in grown_plan.units}

        assert by_term["Python"].mode is CollectionMode.INCREMENTAL
        assert by_term["Django"].mode is CollectionMode.INCREMENTAL
        assert by_term["RAG pipelines"].mode is CollectionMode.BOOTSTRAP
        assert by_term["FastAPI"].mode is CollectionMode.BOOTSTRAP
        assert by_term["RAG pipelines"].hours_old == BOOTSTRAP_HOURS
        service.execute(grown_plan)
        clock.advance(hours=2)

        three_groups = make_profile(["Python", "RAG pipelines", "FastAPI"])
        removed_plan = plan_for(three_groups)

        assert {unit.unit.search_term for unit in removed_plan.units} == {
            "Python",
            "RAG pipelines",
            "FastAPI",
        }
        retired_django = [
            state.unit_id
            for state in store.list_states()
            if store.is_retired(state.unit_id)
        ]
        assert len(retired_django) == 1

        restored_plan = plan_for(four_groups)
        restored_by_term = {unit.unit.search_term: unit for unit in restored_plan.units}

        assert restored_by_term["Django"].mode is CollectionMode.BOOTSTRAP
        assert restored_by_term["Django"].hours_old == BOOTSTRAP_HOURS
        assert restored_by_term["Python"].mode is CollectionMode.INCREMENTAL
        service.execute(restored_plan)
        clock.advance(hours=2)

        relocated = make_profile(
            ["Python", "Django", "RAG pipelines", "FastAPI"],
            location="Mumbai",
        )
        relocated_plan = plan_for(relocated)

        assert len(relocated_plan.units) == 4
        assert {unit.mode for unit in relocated_plan.units} == {
            CollectionMode.BOOTSTRAP
        }
        assert {unit.unit.location for unit in relocated_plan.units} == {"Mumbai"}
        assert (
            len(
                [
                    state
                    for state in store.list_states()
                    if store.is_retired(state.unit_id)
                ]
            )
            == 4
        )

    def test_relocating_and_returning_bootstraps_again(self) -> None:
        """Returning to a previous market is a fresh crawl, not a resume."""

        clock = MutableClock(BASE_TIME)
        service, store, _sources = build_three_board_service(clock, set())
        planner = CollectionPlanner(store, clock=clock)
        bengaluru = make_profile(["Python"], location="Bengaluru")
        mumbai = make_profile(["Python"], location="Mumbai")

        planner.synchronize_retirements([bengaluru])
        service.execute(planner.plan([bengaluru]))
        clock.advance(hours=2)

        planner.synchronize_retirements([mumbai])
        service.execute(planner.plan([mumbai]))
        clock.advance(hours=2)

        back_plan = CollectionPlanner(store, clock=clock).plan([bengaluru])
        planner.synchronize_retirements([bengaluru])

        assert back_plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert back_plan.units[0].hours_old == BOOTSTRAP_HOURS

    def test_changing_the_country_creates_new_units(self) -> None:
        """A different market country is a different set of postings."""

        clock = MutableClock(BASE_TIME)
        service, store, _sources = build_three_board_service(clock, set())
        planner = CollectionPlanner(store, clock=clock)
        india = make_profile(["Python"], country_code="india")
        usa = make_profile(["Python"], country_code="usa")

        planner.synchronize_retirements([india])
        india_plan = planner.plan([india])
        service.execute(india_plan)
        clock.advance(hours=2)

        planner.synchronize_retirements([usa])
        plan = planner.plan([usa])

        assert plan.units[0].unit.unit_id != india_plan.units[0].unit.unit_id
        assert plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert plan.units[0].hours_old == BOOTSTRAP_HOURS

    def test_an_equivalent_country_spelling_keeps_the_history(self) -> None:
        """Rewriting "india" as "INDIA" is not a market change."""

        clock = MutableClock(BASE_TIME)
        service, store, _sources = build_three_board_service(clock, set())
        planner = CollectionPlanner(store, clock=clock)
        lower = make_profile(["Python"], country_code="india")

        planner.synchronize_retirements([lower])
        service.execute(planner.plan([lower]))
        clock.advance(hours=2)

        upper = make_profile(["Python"], country_code="INDIA")
        planner.synchronize_retirements([upper])
        plan = planner.plan([upper])

        assert plan.units[0].unit.unit_id == planner.plan([lower]).units[0].unit.unit_id
        assert plan.units[0].mode is CollectionMode.INCREMENTAL

    def test_a_keyword_already_collected_by_another_profile_needs_no_bootstrap(
        self,
    ) -> None:
        """A shared unit is only ever bootstrapped once."""

        clock = MutableClock(BASE_TIME)
        service, store, _sources = build_three_board_service(clock, set())
        planner = CollectionPlanner(store, clock=clock)
        owner = make_profile(["Python"], name="Owner")
        newcomer = make_profile(["Python"], name="Newcomer")

        planner.synchronize_retirements([owner])
        service.execute(planner.plan([owner]))
        clock.advance(hours=2)

        both = [owner, newcomer]
        planner.synchronize_retirements(both)
        plan = planner.plan(both)

        assert len(plan.units) == 1
        assert plan.units[0].mode is CollectionMode.INCREMENTAL

    def test_a_pending_board_survives_a_pause_and_resumes_alone(self) -> None:
        """Pausing a profile must freeze its retry debt, not cancel it."""

        clock = MutableClock(BASE_TIME)
        failing = {JobSourceName.INDEED}
        service, store, _sources = build_three_board_service(clock, failing)
        planner = CollectionPlanner(store, clock=clock)
        profile = make_profile(["Python"])

        planner.synchronize_retirements((profile,))
        plan = planner.plan((profile,))
        service.execute(plan)
        unit_id = plan.units[0].unit.unit_id

        paused = make_profile(["Python"], active=False)
        planner.synchronize_retirements((paused,))
        assert planner.plan((paused,)).units == ()
        assert store.is_retired(unit_id) is False

        resumed = make_profile(["Python"])
        planner.synchronize_retirements((resumed,))
        resumed_plan = planner.plan((resumed,))

        assert resumed_plan.units[0].mode is CollectionMode.BOOTSTRAP
        assert resumed_plan.units[0].sources_to_collect == frozenset(
            {JobSourceName.INDEED}
        )


def test_collecting_one_profile_does_not_retire_the_other(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """Two profiles must keep independent incremental schedules."""

    client, _source, _store = api_harness
    first_id = create_profile(
        client, name="First", keywords_list=[{"keywords": "Python"}]
    )
    second_id = create_profile(
        client, name="Second", keywords_list=[{"keywords": "Django"}]
    )

    client.post(f"/api/collect/{first_id}")
    client.post(f"/api/collect/{second_id}")
    client.post(f"/api/collect/{first_id}")

    plan = client.post("/api/collect/plan").json()["units"]
    by_term = {unit["search_term"]: unit for unit in plan}

    assert by_term["Python"]["mode"] == "incremental"
    assert by_term["Django"]["mode"] == "incremental"


def test_an_incremental_failure_through_the_api_keeps_the_unit_incremental(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """The API must not turn a two-hour gap into a fifteen-day crawl."""

    client, source, _store = api_harness
    profile_id = create_profile(client, keywords_list=[{"keywords": "Python"}])
    client.post(f"/api/collect/{profile_id}")

    source.responder = failing_source()
    failed = client.post(f"/api/collect/{profile_id}").json()["units"][0]

    assert failed["mode"] == "incremental"
    assert failed["status"] == "failed"
    assert failed["hours_old"] < BOOTSTRAP_HOURS

    source.responder = completed_with()
    next_plan = client.post("/api/collect/plan").json()["units"][0]

    assert next_plan["mode"] == "incremental"
    assert next_plan["hours_old"] < BOOTSTRAP_HOURS


def test_a_unit_that_only_ever_failed_keeps_its_bootstrap(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """A progress record without a success must never look collected."""

    client, source, _store = api_harness
    profile_id = create_profile(client, keywords_list=[{"keywords": "Python"}])
    source.responder = failing_source()
    failed = client.post(f"/api/collect/{profile_id}").json()["units"][0]

    assert failed["mode"] == "bootstrap"
    assert failed["status"] == "failed"

    source.responder = completed_with()
    plan = client.post("/api/collect/plan").json()["units"][0]

    assert plan["mode"] == "bootstrap"
    assert plan["hours_old"] == BOOTSTRAP_HOURS

    recovered = client.post(f"/api/collect/{profile_id}").json()["units"][0]

    assert recovered["status"] == "completed"


def test_deleting_a_profile_retires_only_its_own_units(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """Removing one profile must not restart the other profile's history."""

    client, _source, _store = api_harness
    kept_id = create_profile(
        client, name="Kept", keywords_list=[{"keywords": "Python"}]
    )
    removed_id = create_profile(
        client, name="Removed", keywords_list=[{"keywords": "Django"}]
    )

    client.post(f"/api/collect/{kept_id}")
    client.post(f"/api/collect/{removed_id}")
    client.delete(f"/api/search-profiles/{removed_id}")

    plan = client.post("/api/collect/plan").json()["units"]
    by_term = {unit["search_term"]: unit for unit in plan}

    assert set(by_term) == {"Python"}
    assert by_term["Python"]["mode"] == "incremental"


def test_deactivating_and_reactivating_a_profile_keeps_its_history(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """Pausing a profile must freeze it, not reset it."""

    client, _source, _store = api_harness
    profile_id = create_profile(client, keywords_list=[{"keywords": "Python"}])
    client.post(f"/api/collect/{profile_id}")

    client.put(
        f"/api/search-profiles/{profile_id}",
        json={
            "name": "Backend Python",
            "keywords_list": [{"keywords": "Python"}],
            "location": "Bengaluru",
            "country_code": "india",
            "active": False,
        },
    )

    paused_plan = client.post("/api/collect/plan").json()["units"]
    assert paused_plan == []

    client.put(
        f"/api/search-profiles/{profile_id}",
        json={
            "name": "Backend Python",
            "keywords_list": [{"keywords": "Python"}],
            "location": "Bengaluru",
            "country_code": "india",
            "active": True,
        },
    )

    resumed_plan = client.post("/api/collect/plan").json()["units"]

    assert len(resumed_plan) == 1
    assert resumed_plan[0]["mode"] == "incremental"
    assert resumed_plan[0]["hours_old"] < BOOTSTRAP_HOURS


def test_changing_the_country_through_the_api_bootstraps_the_new_units(
    api_harness: tuple[TestClient, RecordingSource, InMemoryCollectionStateStore],
) -> None:
    """A new market country is a new set of units and a fresh window."""

    client, _source, _store = api_harness
    profile_id = create_profile(client, keywords_list=[{"keywords": "Python"}])
    client.post(f"/api/collect/{profile_id}")
    before = client.post("/api/collect/plan").json()["units"][0]
    assert before["mode"] == "incremental"

    client.put(
        f"/api/search-profiles/{profile_id}",
        json={
            "name": "Backend Python",
            "keywords_list": [{"keywords": "Python"}],
            "location": "Bengaluru",
            "country_code": "usa",
            "active": True,
        },
    )

    after = client.post("/api/collect/plan").json()["units"][0]

    assert after["mode"] == "bootstrap"
    assert after["hours_old"] == BOOTSTRAP_HOURS
    assert after["country_code"] == "usa"
