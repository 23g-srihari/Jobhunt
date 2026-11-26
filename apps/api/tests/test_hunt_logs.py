"""Tests for Hunt Logs, IST grouping, board failure logs, and SQLite purge."""

import asyncio
from datetime import UTC, datetime, timedelta, timezone
from http import HTTPStatus
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import HttpUrl

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.contracts import (
    CollectionError,
    CollectionErrorCategory,
    DiscoveredJobPosting,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
    SearchKeywords,
    SearchProfile,
    build_job_identifier,
)
from jobhunt_api.modules.collection.job_source import JobDescriptionFetcher, JobSource
from jobhunt_api.modules.collection.observability import LogEventBroadcaster
from jobhunt_api.modules.collection.orchestrator import (
    MasterCollectionOrchestrator,
    OrchestratorComponents,
)
from jobhunt_api.modules.collection.planning import InMemoryCollectionStateStore
from jobhunt_api.modules.collection.profiles.service import SearchProfileService
from jobhunt_api.modules.collection.runners import (
    EnricherPacing,
    JobDescriptionEnricher,
)
from jobhunt_api.modules.collection.storage import (
    ApprovedJobRecord,
    JobHuntRepository,
    get_connection,
    init_database,
)
from jobhunt_api.modules.collection.storage.hunt_summary import (
    fetch_hunt_activities,
    fetch_hunt_sessions,
)
from jobhunt_api.modules.collection.storage.maintenance import run_startup_maintenance

IST = timezone(timedelta(hours=5, minutes=30))


class _ActiveSchedulerOrchestrator:
    is_scheduler_active = True
    is_running = False


class _RunningOrchestratorStub:
    is_scheduler_active = False
    is_running = True


class _SuccessCollector(JobSource):
    def __init__(
        self, source: JobSourceName, jobs: tuple[DiscoveredJobPosting, ...]
    ) -> None:
        self._source = source
        self._jobs = jobs

    @property
    def source_name(self) -> JobSourceName:
        return self._source

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        return JobCollectionResult(jobs=self._jobs)


class _FailingCollector(JobSource):
    def __init__(
        self,
        source: JobSourceName,
        error_message: str,
        category: CollectionErrorCategory = CollectionErrorCategory.PROVIDER_ERROR,
    ) -> None:
        self._source = source
        self._error = error_message
        self._category = category

    @property
    def source_name(self) -> JobSourceName:
        return self._source

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        return JobCollectionResult(
            errors=(CollectionError(category=self._category, message=self._error),)
        )


class _CrashingDescFetcher(JobDescriptionFetcher):
    def fetch_description(self, source: JobSourceName, job_link: str) -> str | None:
        raise TimeoutError("Read timed out waiting for job description")


def _make_job(
    source: JobSourceName,
    external_id: str,
    role: str,
    company: str,
    collected_at: datetime,
    *,
    description: str | None = "A" * 100,
) -> DiscoveredJobPosting:
    return DiscoveredJobPosting(
        job_id=build_job_identifier(source, external_id),
        source=source,
        role=role,
        company=company,
        location="Bengaluru",
        job_link=HttpUrl(f"https://example.com/{source.value}/{external_id}"),
        description=description,
        collected_at=collected_at,
    )


def test_hunt_logs_empty_database_and_storage_stats(tmp_path: Path) -> None:
    """Empty SQLite database returns empty lists and zeroed storage stats."""
    db_path = tmp_path / "empty_hunt.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    client = TestClient(create_app(repository=repo))

    assert client.get("/api/hunt/sessions").json() == {"sessions": []}
    assert client.get("/api/hunt/activities").json() == {"activities": []}

    stats = client.get("/api/hunt/storage/stats").json()
    assert stats["raw_jobs_count"] == 0
    assert stats["approved_jobs_count"] == 0
    assert stats["logs_count"] == 0
    assert stats["retention_days"] == 20
    assert stats["db_size_bytes"] > 0


def test_hunt_logs_ist_midnight_boundary_grouping_and_filtering(tmp_path: Path) -> None:
    """UTC timestamps convert cleanly to IST calendar dates around midnight."""
    db_path = tmp_path / "ist_hunt.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)

    # 18:00 UTC = 23:30 IST on 2026-11-26; 19:00 UTC = 00:30 IST on 2026-11-27
    ts_ist_nov26 = datetime(2026, 11, 26, 18, 0, 0, tzinfo=UTC)
    ts_ist_nov27 = datetime(2026, 11, 26, 19, 0, 0, tzinfo=UTC)

    repo.save_jobs(
        [
            _make_job(JobSourceName.LINKEDIN, "j1", "Backend Eng", "A", ts_ist_nov26),
            _make_job(JobSourceName.INDEED, "j2", "Systems Eng", "B", ts_ist_nov27),
        ]
    )
    repo.save_log(
        level="INFO",
        source="ORCHESTRATOR",
        message="Late night Nov 26 IST",
        timestamp=ts_ist_nov26,
    )
    repo.save_log(
        level="INFO",
        source="SCHEDULER",
        message="Early morning Nov 27 IST",
        timestamp=ts_ist_nov27,
    )

    sessions = fetch_hunt_sessions(db_path, tz=IST)
    assert [s["id"] for s in sessions] == ["2026-11-27", "2026-11-26"]
    assert sessions[0]["mode"] == "AUTONOMOUS"
    assert sessions[0]["jobs_scanned"] == 1
    assert sessions[1]["mode"] == "TACTICAL"
    assert sessions[1]["jobs_scanned"] == 1

    act_26 = fetch_hunt_activities(db_path, date_prefix="2026-11-26", tz=IST)
    act_27 = fetch_hunt_activities(db_path, date_prefix="2026-11-27", tz=IST)
    assert [a["message"] for a in act_26] == ["Late night Nov 26 IST"]
    assert [a["message"] for a in act_27] == ["Early morning Nov 27 IST"]


def test_orchestrator_emits_board_failures_throttles_and_success_logs(
    tmp_path: Path,
) -> None:
    """Failed/throttled boards emit ERROR/WARNING logs without hiding healthy boards."""
    db_path = tmp_path / "board_failures.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    profile_service = SearchProfileService(db_path=db_path, max_profiles=5)
    profile_service.create_profile(
        SearchProfile(
            name="Backend Role",
            keywords_list=(SearchKeywords(keywords="Python Engineer"),),
            location="Bengaluru",
        )
    )
    broadcaster = LogEventBroadcaster()
    now_fixed = datetime(2026, 11, 26, 12, 0, tzinfo=IST)
    indeed_job = _make_job(
        JobSourceName.INDEED, "ok-1", "Python Engineer", "OkCorp", now_fixed
    )

    orchestrator = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=InMemoryCollectionStateStore(),
            profile_service=profile_service,
            collectors=(
                _FailingCollector(
                    JobSourceName.LINKEDIN,
                    "429 Too Many Requests",
                    CollectionErrorCategory.RATE_LIMITED,
                ),
                _SuccessCollector(JobSourceName.INDEED, (indeed_job,)),
                _FailingCollector(
                    JobSourceName.NAUKRI,
                    "Connection reset by peer",
                    CollectionErrorCategory.PROVIDER_ERROR,
                ),
            ),
            broadcaster=broadcaster,
            clock=lambda: now_fixed,
        )
    )

    outcome = asyncio.run(orchestrator.run_collection(ignore_blackout=True))
    assert outcome.unique_jobs_saved == 1

    logs = fetch_hunt_activities(db_path, limit=50, tz=IST)
    by_source = {str(entry["source"]): entry for entry in logs}
    assert "LINKEDIN" in by_source
    assert by_source["LINKEDIN"]["level"] == "WARNING"
    assert "Throttled" in str(by_source["LINKEDIN"]["message"])

    assert "NAUKRI" in by_source
    assert by_source["NAUKRI"]["level"] == "ERROR"
    assert "Failed" in str(by_source["NAUKRI"]["message"])

    assert "INDEED" in by_source
    assert by_source["INDEED"]["level"] == "INFO"
    assert "1 jobs" in str(by_source["INDEED"]["message"])


def test_enricher_marks_failed_status_in_sqlite_and_surfaces_in_hunt_logs(
    tmp_path: Path,
) -> None:
    """Enricher exception marks job FAILED so retries stop and Hunt Logs reports it."""
    db_path = tmp_path / "enricher_failed.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    ts = datetime.now(IST)
    job = _make_job(
        JobSourceName.LINKEDIN,
        "li-crash",
        "Staff Backend",
        "CrashCorp",
        ts,
        description=None,
    )
    repo.save_jobs([job])

    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=_CrashingDescFetcher(),
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
    )
    report = enricher.enrich_pending_jobs()
    assert report.failed_count == 1
    assert len(repo.get_pending_description_jobs()) == 0

    with get_connection(db_path) as conn:
        status = conn.execute(
            "SELECT enrichment_status FROM raw_job_hunt WHERE job_id = ?", (job.job_id,)
        ).fetchone()[0]
        assert status == "FAILED"

    client = TestClient(create_app(repository=repo))
    session = client.get("/api/hunt/sessions").json()["sessions"][0]
    linkedin = next(p for p in session["platforms"] if p["source"] == "linkedin")
    assert linkedin["rejections"][0]["status"] == "FAILED"
    assert linkedin["rejections"][0]["title"] == "Staff Backend"


def test_zero_job_crash_creates_halted_card_and_ignores_storage_only_days(
    tmp_path: Path,
) -> None:
    """A 0-job crash shows as HALTED; STORAGE-only days do not create empty cards."""
    db_path = tmp_path / "halted_zero.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)

    crash_day = datetime(2026, 11, 25, 14, 0, tzinfo=UTC)
    storage_only_day = datetime(2026, 11, 24, 9, 0, tzinfo=UTC)
    repo.save_log(
        level="ERROR",
        source="ORCHESTRATOR",
        message="Halted: 0 resumes uploaded.",
        timestamp=crash_day,
    )
    repo.save_log(
        level="INFO",
        source="STORAGE",
        message="Startup auto-cleanup ran.",
        timestamp=storage_only_day,
    )

    sessions = fetch_hunt_sessions(db_path, tz=IST)
    assert len(sessions) == 1
    assert sessions[0]["id"] == "2026-11-25"
    assert sessions[0]["status"] == "HALTED"
    assert sessions[0]["jobs_scanned"] == 0


def test_hunt_logs_top5_cap_active_status_and_validation_errors(
    tmp_path: Path,
) -> None:
    """Top hits cap at 5 descending, ACTIVE marks running, invalid inputs give 422."""
    db_path = tmp_path / "top5_hunt.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    now_local = datetime.now().astimezone()

    jobs = [
        _make_job(JobSourceName.LINKEDIN, f"k-{i}", f"Role {i}", f"Corp {i}", now_local)
        for i in range(7)
    ]
    repo.save_jobs(jobs)
    for i, job in enumerate(jobs):
        repo.save_ai_evaluation_result(
            job.job_id,
            "APPROVED",
            approved_record=ApprovedJobRecord(
                matched_slot=1,
                matched_name="Resume 1",
                score=75 + i * 3,
                rationale=f"Fit {i}",
                all_scores_json='{"1": 80}',
            ),
        )

    app = create_app(repository=repo)
    app.state.orchestrator = _ActiveSchedulerOrchestrator()
    client = TestClient(app)
    session = client.get("/api/hunt/sessions").json()["sessions"][0]
    assert session["status"] == "ACTIVE"
    linkedin = next(p for p in session["platforms"] if p["source"] == "linkedin")
    scores = [h["match_score"] for h in linkedin["top_hits"]]
    assert len(scores) == 5
    assert scores == [93, 90, 87, 84, 81]

    assert client.get("/api/hunt/activities?date=bad").status_code == 422
    assert client.get("/api/hunt/activities?date=2026-02-31").status_code == 422
    assert client.get("/api/hunt/sessions?limit=0").status_code == 422
    assert client.get("/api/hunt/sessions?limit=91").status_code == 422
    assert (
        client.post("/api/hunt/maintenance/purge?retention_days=0").status_code == 422
    )


def test_startup_cleanup_and_purge_guard_while_sweep_running(tmp_path: Path) -> None:
    """Startup purge prunes >20d data & compacts; manual purge returns 409 mid-sweep."""
    db_path = tmp_path / "retention_hunt.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)

    now = datetime.now(UTC)
    expired = now - timedelta(days=20, hours=1)
    fresh = now - timedelta(days=2)

    old_job = _make_job(JobSourceName.LINKEDIN, "old-1", "Old", "OldCorp", expired)
    fresh_job = _make_job(JobSourceName.LINKEDIN, "new-1", "New", "NewCorp", fresh)
    repo.save_jobs([old_job, fresh_job])
    for job in (old_job, fresh_job):
        repo.save_ai_evaluation_result(
            job.job_id,
            "APPROVED",
            approved_record=ApprovedJobRecord(
                matched_slot=1,
                matched_name="R1",
                score=88,
                rationale="Ok",
                all_scores_json="{}",
            ),
        )
    repo.save_log(
        level="INFO", source="ORCHESTRATOR", message="Old log", timestamp=expired
    )
    repo.save_log(
        level="INFO", source="ORCHESTRATOR", message="Fresh log", timestamp=fresh
    )

    # Guard: manual purge returns 409 Conflict if sweep is running
    busy_app = create_app(repository=repo)
    busy_app.state.orchestrator = _RunningOrchestratorStub()
    busy_client = TestClient(busy_app)
    assert (
        busy_client.post("/api/hunt/maintenance/purge").status_code
        == HTTPStatus.CONFLICT
    )

    # Startup maintenance prunes expired rows and leaves fresh rows intact
    purged_jobs, purged_logs = run_startup_maintenance(db_path, retention_days=20)
    assert purged_jobs == 1
    assert purged_logs == 1

    idle_client = TestClient(create_app(repository=repo))
    stats = idle_client.get("/api/hunt/storage/stats").json()
    assert stats["raw_jobs_count"] == 1
    assert stats["approved_jobs_count"] == 1
    # 1 fresh log + 1 STORAGE startup cleanup log
    assert stats["logs_count"] == 2
