"""Edge-case and restart-persistence tests for SqliteCollectionStateStore."""

import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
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
    PlannedCollectionService,
    SearchUnitState,
    SqliteCollectionStateStore,
)
from jobhunt_api.modules.collection.storage import JobHuntRepository
from jobhunt_api.modules.resumes import ResumeStorageManager

UNIT_A = "a" * 64
UNIT_B = "b" * 64
UNIT_UNKNOWN = "f" * 64
BASE_TIME = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)


class _StubSource(JobSource):
    """Minimal configurable job source for planner restart tests."""

    def __init__(
        self,
        source_name: JobSourceName,
        responder: Callable[[JobSearchRequest], JobCollectionResult],
    ) -> None:
        self._source_name = source_name
        self._responder = responder
        self.requests: list[JobSearchRequest] = []

    @property
    def source_name(self) -> JobSourceName:
        return self._source_name

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        self.requests.append(search_request)
        return self._responder(search_request)


def _success_result(_request: JobSearchRequest) -> JobCollectionResult:
    return JobCollectionResult()


def _error_result(_request: JobSearchRequest) -> JobCollectionResult:
    return JobCollectionResult(
        errors=(
            CollectionError(
                category=CollectionErrorCategory.PROVIDER_ERROR,
                message="Upstream error",
                retryable=True,
            ),
        )
    )


def _responder_for(
    source: JobSourceName, failing: set[JobSourceName]
) -> Callable[[JobSearchRequest], JobCollectionResult]:
    def respond(request: JobSearchRequest) -> JobCollectionResult:
        return _error_result(request) if source in failing else _success_result(request)

    return respond


def _sample_profile() -> SearchProfile:
    return SearchProfile(
        name="Backend Python",
        keywords_list=(SearchKeywords(keywords="Python, FastAPI"),),
        location="Bengaluru",
        country_code="india",
        active=True,
    )


def test_unknown_unit_returns_none_and_not_retired(tmp_path: Path) -> None:
    """Missing units must not appear stored or retired."""
    store = SqliteCollectionStateStore(tmp_path / "jobhunt.db")

    assert store.get_state(UNIT_UNKNOWN) is None
    assert store.is_retired(UNIT_UNKNOWN) is False
    assert store.list_states() == ()


def test_full_state_roundtrip_survives_reopen(tmp_path: Path) -> None:
    """Every SearchUnitState field must round-trip identically after reopening."""
    db_file = tmp_path / "jobhunt.db"
    store = SqliteCollectionStateStore(db_file)
    expected = SearchUnitState(
        unit_id=UNIT_A,
        bootstrapped_at=BASE_TIME - timedelta(hours=10),
        last_collected_at=BASE_TIME - timedelta(hours=2),
        consecutive_failures=2,
        completed_sources=frozenset({JobSourceName.LINKEDIN, JobSourceName.INDEED}),
        pending_sources=frozenset({JobSourceName.NAUKRI}),
        last_success_by_source={
            JobSourceName.LINKEDIN: BASE_TIME - timedelta(hours=2),
            JobSourceName.INDEED: BASE_TIME - timedelta(hours=5),
        },
        source_failures={JobSourceName.NAUKRI: 2},
        quarantined_sources={JobSourceName.NAUKRI: "406 rate limit"},
        active_run_id="run-42",
    )
    store.save_state(expected)

    reopened = SqliteCollectionStateStore(db_file)
    restored = reopened.get_state(UNIT_A)

    assert restored == expected
    assert restored is not None
    assert restored.bootstrapped_at is not None
    assert restored.bootstrapped_at.tzinfo == UTC
    assert reopened.list_states() == (expected,)


def test_partial_three_board_bootstrap_resumes_across_restart(tmp_path: Path) -> None:
    """Partial 3-board bootstrap debt survives restart until the failed board clears."""
    db_file = tmp_path / "jobhunt.db"
    failing: set[JobSourceName] = {JobSourceName.NAUKRI}
    now = BASE_TIME

    def make_sources() -> tuple[_StubSource, ...]:
        return tuple(
            _StubSource(source, _responder_for(source, failing))
            for source in JobSourceName
        )

    profile = _sample_profile()
    store_run1 = SqliteCollectionStateStore(db_file)
    plan1 = CollectionPlanner(store_run1, clock=lambda: now).plan((profile,))
    PlannedCollectionService(make_sources(), store_run1, clock=lambda: now).execute(
        plan1
    )

    now = BASE_TIME + timedelta(hours=2)
    store_run2 = SqliteCollectionStateStore(db_file)
    plan2 = CollectionPlanner(store_run2, clock=lambda: now).plan((profile,))

    assert len(plan2.units) == 1
    assert plan2.units[0].mode is CollectionMode.BOOTSTRAP
    assert plan2.units[0].hours_old_by_source == {JobSourceName.NAUKRI: 360}

    failing.clear()
    PlannedCollectionService(make_sources(), store_run2, clock=lambda: now).execute(
        plan2
    )

    now = BASE_TIME + timedelta(hours=6)
    store_run3 = SqliteCollectionStateStore(db_file)
    plan3 = CollectionPlanner(store_run3, clock=lambda: now).plan((profile,))

    assert plan3.units[0].mode is CollectionMode.INCREMENTAL
    assert plan3.units[0].hours_old_by_source == {
        JobSourceName.LINKEDIN: 8,
        JobSourceName.INDEED: 8,
        JobSourceName.NAUKRI: 6,
    }


def test_retire_unknown_unit_keeps_state_empty(tmp_path: Path) -> None:
    """Retiring an unseen unit records retirement without inventing progress state."""
    db_file = tmp_path / "jobhunt.db"
    store = SqliteCollectionStateStore(db_file)
    store.retire_unit(UNIT_UNKNOWN)

    reopened = SqliteCollectionStateStore(db_file)
    assert reopened.is_retired(UNIT_UNKNOWN) is True
    assert reopened.get_state(UNIT_UNKNOWN) is None
    assert reopened.list_states() == ()


def test_retirement_and_clear_preserve_state_and_safe_noop(tmp_path: Path) -> None:
    """Retiring or clearing must preserve recorded state and handle missing rows."""
    db_file = tmp_path / "jobhunt.db"
    store = SqliteCollectionStateStore(db_file)
    initial = SearchUnitState(unit_id=UNIT_A, bootstrapped_at=BASE_TIME)
    updated = SearchUnitState(
        unit_id=UNIT_A,
        bootstrapped_at=BASE_TIME,
        last_collected_at=BASE_TIME + timedelta(hours=1),
    )

    store.clear_retirement(UNIT_UNKNOWN)
    assert store.is_retired(UNIT_UNKNOWN) is False

    store.save_state(initial)
    store.retire_unit(UNIT_A)
    store.save_state(updated)

    reopened = SqliteCollectionStateStore(db_file)
    assert reopened.is_retired(UNIT_A) is True
    assert reopened.get_state(UNIT_A) == updated

    reopened.clear_retirement(UNIT_A)
    reopened_again = SqliteCollectionStateStore(db_file)
    assert reopened_again.is_retired(UNIT_A) is False
    assert reopened_again.get_state(UNIT_A) == updated


def test_list_states_sorted_by_unit_id_and_skips_retired_only_rows(
    tmp_path: Path,
) -> None:
    """list_states returns stored states deterministically sorted by unit_id."""
    store = SqliteCollectionStateStore(tmp_path / "jobhunt.db")
    state_b = SearchUnitState(unit_id=UNIT_B, bootstrapped_at=BASE_TIME)
    state_a = SearchUnitState(unit_id=UNIT_A, bootstrapped_at=BASE_TIME)

    store.save_state(state_b)
    store.retire_unit(UNIT_UNKNOWN)
    store.save_state(state_a)

    assert store.list_states() == (state_a, state_b)


def test_corrupt_state_json_is_ignored_without_crashing(tmp_path: Path) -> None:
    """Corrupt JSON in one row must degrade to None without breaking other rows."""
    db_file = tmp_path / "jobhunt.db"
    store = SqliteCollectionStateStore(db_file)
    valid = SearchUnitState(unit_id=UNIT_A, bootstrapped_at=BASE_TIME)
    store.save_state(valid)

    with sqlite3.connect(db_file) as conn:
        conn.execute(
            """
            INSERT INTO collection_state (unit_id, state_json, retired, updated_at)
            VALUES (?, ?, 0, ?);
            """,
            (UNIT_B, "{corrupt-json", BASE_TIME.isoformat()),
        )
        conn.execute(
            """
            INSERT INTO collection_state (unit_id, state_json, retired, updated_at)
            VALUES (?, ?, 0, ?);
            """,
            ("c" * 64, "[]", BASE_TIME.isoformat()),
        )
        conn.commit()

    assert store.get_state(UNIT_B) is None
    assert store.get_state("c" * 64) is None
    assert store.list_states() == (valid,)


def test_concurrent_thread_writes_and_reads(tmp_path: Path) -> None:
    """Concurrent multi-thread access must succeed cleanly under WAL locking."""
    store = SqliteCollectionStateStore(tmp_path / "jobhunt.db")

    def worker(idx: int) -> str:
        unit_id = f"{idx:064x}"
        state = SearchUnitState(
            unit_id=unit_id,
            bootstrapped_at=BASE_TIME + timedelta(minutes=idx),
        )
        store.save_state(state)
        if idx % 2 == 0:
            store.retire_unit(unit_id)
        loaded = store.get_state(unit_id)
        assert loaded == state
        return unit_id

    with ThreadPoolExecutor(max_workers=8) as pool:
        unit_ids = list(pool.map(worker, range(16)))

    assert len(store.list_states()) == 16
    for idx, uid in enumerate(unit_ids):
        assert store.is_retired(uid) is (idx % 2 == 0)


def test_create_app_uses_sqlite_state_across_restart(tmp_path: Path) -> None:
    """Recreating the FastAPI app keeps incremental mode across restarts."""
    db_file = tmp_path / "jobhunt.db"
    resume_dir = tmp_path / "resumes"
    collectors = tuple(_StubSource(src, _success_result) for src in JobSourceName)

    app1 = create_app(
        repository=JobHuntRepository(db_file),
        resume_manager=ResumeStorageManager(db_path=db_file, storage_dir=resume_dir),
        collectors=collectors,
    )
    client1 = TestClient(app1)
    created = client1.post(
        "/api/search-profiles",
        json={
            "name": "Python Roles",
            "keywords_list": [{"keywords": "Python, FastAPI"}],
            "location": "Bengaluru",
            "country_code": "india",
            "active": True,
        },
    )
    assert created.status_code == 201
    profile_id = created.json()["profile_id"]

    collect_resp = client1.post(f"/api/collect/{profile_id}")
    assert collect_resp.status_code == 200
    assert collect_resp.json()["units"][0]["mode"] == "bootstrap"
    assert collect_resp.json()["units"][0]["hours_old"] == 360

    # Simulate full backend restart with a fresh create_app() instance
    app2 = create_app(
        repository=JobHuntRepository(db_file),
        resume_manager=ResumeStorageManager(db_path=db_file, storage_dir=resume_dir),
        collectors=collectors,
    )
    client2 = TestClient(app2)
    plan_resp = client2.post("/api/collect/plan")
    assert plan_resp.status_code == 200
    planned_units = plan_resp.json()["units"]
    assert len(planned_units) == 1
    assert planned_units[0]["mode"] == "incremental"
    assert planned_units[0]["hours_old"] < 360
