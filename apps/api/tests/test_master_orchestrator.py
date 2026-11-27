"""Automated tests for master orchestrator switch, concurrency lock, and routes."""

import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from pydantic import HttpUrl

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.contracts import (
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
from jobhunt_api.modules.collection.scheduler import (
    BoundedCollectionScheduler,
    SqliteSchedulerStateStore,
)
from jobhunt_api.modules.collection.storage import JobHuntRepository, init_database
from jobhunt_api.modules.resumes import ResumeStorageManager


class FakeCollector(JobSource):
    """Stub collector producing predictable jobs for orchestration tests."""

    def __init__(
        self,
        source_name: JobSourceName = JobSourceName.LINKEDIN,
        on_collect: Callable[[JobSearchRequest], None] | None = None,
    ) -> None:
        self._source_name = source_name
        self._on_collect = on_collect
        self.calls: list[str] = []

    @property
    def source_name(self) -> JobSourceName:
        return self._source_name

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        self.calls.append(search_request.role)
        if self._on_collect is not None:
            self._on_collect(search_request)
        url = f"https://www.linkedin.com/jobs/view/{search_request.role[:8]}"
        job = DiscoveredJobPosting(
            job_id=build_job_identifier(self._source_name, url),
            source=self._source_name,
            company="Orchestrator Corp",
            role=search_request.role,
            location=search_request.location,
            job_link=HttpUrl(url),
            date_posted=date(2026, 11, 15),
            description="Orchestrator test description",
            is_remote=False,
            collected_at=datetime.now(UTC),
        )
        return JobCollectionResult(jobs=(job,), errors=(), warnings=())


def _build_test_orchestrator(
    tmp_path: Path,
    *,
    clock: datetime | None = None,
    profiles: Sequence[SearchProfile] = (),
    with_resume: bool = True,
    collector: JobSource | None = None,
) -> tuple[MasterCollectionOrchestrator, JobHuntRepository, ResumeStorageManager]:
    db_file = tmp_path / "jobhunt.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_path=db_file, storage_dir=tmp_path / "resumes")
    if with_resume:
        resume_mgr.save_resume(
            slot=1,
            custom_name="Default Test Resume",
            raw_markdown="# Experience\n- 8+ years Software Engineer.",
        )

    state_store = InMemoryCollectionStateStore()
    profile_service = SearchProfileService(db_path=db_file)
    for profile in profiles:
        profile_service.create_profile(profile)

    def eval_clock() -> datetime:
        return clock or datetime(2026, 11, 15, 12, 0, tzinfo=UTC)

    broadcaster = LogEventBroadcaster()
    active_collector = collector or FakeCollector()

    orchestrator = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=state_store,
            profile_service=profile_service,
            collectors=(active_collector,),
            broadcaster=broadcaster,
            scheduler=BoundedCollectionScheduler(clock=eval_clock),
            clock=eval_clock,
            resume_manager=resume_mgr,
        )
    )
    return orchestrator, repo, resume_mgr


def test_start_readiness_endpoint(tmp_path: Path) -> None:
    """GET /api/system/readiness verifies resume and search batch presence."""
    orchestrator, repo, resume_mgr = _build_test_orchestrator(
        tmp_path, with_resume=False
    )
    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    res = client.get("/api/system/readiness")
    assert res.status_code == 200
    data = res.json()
    assert data["can_start"] is False
    assert "At least 1 markdown resume is required." in data["missing_requirements"]
    assert data["is_bootstrap_complete"] is False
    assert data["scheduler_active"] is False

    # Add a resume
    resume_mgr.save_resume(1, "Test Resume", "# 8 years Software Engineer")
    res2 = client.get("/api/system/readiness")
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["total_resumes"] == 1
    # Still missing active batch
    assert data2["can_start"] is False
    assert (
        "At least 1 active search batch with location is required."
        in data2["missing_requirements"]
    )


def test_scheduler_start_requires_active_target_role_and_supports_stop(
    tmp_path: Path,
) -> None:
    """POST /api/scheduler/start validates target roles; starts/stops cleanly."""
    orchestrator, repo, resume_mgr = _build_test_orchestrator(
        tmp_path,
        clock=datetime(2026, 11, 15, 16, 30, tzinfo=UTC),  # quiet blackout window
    )
    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    # Without any target role configured, start fails cleanly with 400
    r_missing = client.post("/api/scheduler/start")
    assert r_missing.status_code == 400
    assert "search batches" in r_missing.json()["detail"].lower()

    # Add active target role and verify scheduler starts and stops cleanly
    orchestrator._profile_service.create_profile(
        SearchProfile(
            name="Backend Python",
            keywords_list=(SearchKeywords(keywords="Python, FastAPI"),),
            location="Bengaluru",
        )
    )
    r_start = client.post("/api/scheduler/start")
    assert r_start.status_code == 200
    assert r_start.json()["active"] is True

    r_stop = client.post("/api/scheduler/stop")
    assert r_stop.status_code == 200
    assert r_stop.json()["active"] is False


def test_limits_allow_up_to_four_resumes_and_five_target_roles_only(
    tmp_path: Path,
) -> None:
    """Readiness and hunt accept 4 resumes / 5 roles and reject counts above cap."""
    profiles = [
        SearchProfile(
            name=f"Role {i + 1}",
            keywords_list=(SearchKeywords(keywords=f"Python{i + 1}"),),
            location="Bengaluru",
        )
        for i in range(5)
    ]
    orchestrator, repo, resume_mgr = _build_test_orchestrator(
        tmp_path,
        profiles=profiles,
        clock=datetime(2026, 11, 15, 16, 30, tzinfo=UTC),
    )
    for slot in (2, 3, 4):
        resume_mgr.save_resume(slot, f"Resume {slot}", f"# Experience {slot} years")

    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    ready = client.get("/api/system/readiness")
    assert ready.status_code == 200
    assert ready.json()["can_start"] is True
    assert ready.json()["total_resumes"] == 4

    # Adding a 6th active target role directly violates max 5 limit
    orchestrator._profile_service.create_profile(
        SearchProfile(
            name="Role 6",
            keywords_list=(SearchKeywords(keywords="Go"),),
            location="Remote",
        )
    )
    over_roles = client.get("/api/system/readiness")
    assert over_roles.json()["can_start"] is False
    assert any("Maximum 5" in m for m in over_roles.json()["missing_requirements"])

    r_start = client.post("/api/scheduler/start")
    assert r_start.status_code == 400
    assert "Maximum 5" in r_start.json()["detail"]

    r_collect = client.post("/api/collect/run?ignore_blackout=true")
    assert r_collect.status_code == 400
    assert "Maximum 5" in r_collect.json()["detail"]


def test_readiness_rejects_over_four_resumes(tmp_path: Path) -> None:
    """If DB contains > 4 resumes, readiness and HUNT fail cleanly with error."""
    profile = SearchProfile(
        name="Backend Python",
        keywords_list=(SearchKeywords(keywords="Python"),),
        location="Bengaluru",
    )
    orchestrator, repo, resume_mgr = _build_test_orchestrator(
        tmp_path, profiles=(profile,)
    )
    mock_listing = MagicMock()
    mock_listing.resumes = [MagicMock() for _ in range(5)]
    mock_listing.can_start_collection = True
    resume_mgr.list_resumes = MagicMock(return_value=mock_listing)  # type: ignore[method-assign]

    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    ready = client.get("/api/system/readiness").json()
    assert ready["can_start"] is False
    assert any("Maximum 4" in m for m in ready["missing_requirements"])
    assert client.post("/api/scheduler/start").status_code == 400
    assert client.post("/api/collect/run?ignore_blackout=true").status_code == 400


def test_inactive_target_roles_count_as_zero_for_hunt(tmp_path: Path) -> None:
    """Only active target roles satisfy the >= 1 requirement to start HUNT."""
    inactive = SearchProfile(
        name="Paused Search",
        keywords_list=(SearchKeywords(keywords="Python"),),
        location="Bengaluru",
        active=False,
    )
    orchestrator, repo, resume_mgr = _build_test_orchestrator(
        tmp_path, profiles=(inactive,)
    )
    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    assert client.get("/api/system/readiness").json()["can_start"] is False
    assert client.post("/api/scheduler/start").status_code == 400
    assert client.post("/api/collect/run?ignore_blackout=true").status_code == 400


def test_mid_sweep_halts_immediately_when_resumes_deleted(tmp_path: Path) -> None:
    """Deleting the last resume mid-sweep stops remaining units & saves 0 jobs."""
    profiles = [
        SearchProfile(
            name="Role One",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        ),
        SearchProfile(
            name="Role Two",
            keywords_list=(SearchKeywords(keywords="FastAPI"),),
            location="Pune",
        ),
    ]
    holder: dict[str, ResumeStorageManager] = {}

    def _delete_resume_during_unit1(_: JobSearchRequest) -> None:
        holder["mgr"].delete_resume(1)

    collector = FakeCollector(on_collect=_delete_resume_during_unit1)
    orchestrator, repo, resume_mgr = _build_test_orchestrator(
        tmp_path, profiles=profiles, collector=collector
    )
    holder["mgr"] = resume_mgr

    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    res = client.post("/api/collect/run?ignore_blackout=true")
    assert res.status_code == 400
    assert "at least 1 valid markdown resume" in res.json()["detail"]
    assert len(collector.calls) == 1
    assert repo.get_jobs(limit=10) == []


def test_mid_sweep_halts_and_stops_scheduler_when_target_roles_deleted(
    tmp_path: Path,
) -> None:
    """Deleting all target roles mid-slot halts units, skips match, stops scheduler."""
    profiles = [
        SearchProfile(
            name="Role One",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        ),
        SearchProfile(
            name="Role Two",
            keywords_list=(SearchKeywords(keywords="FastAPI"),),
            location="Pune",
        ),
    ]
    svc_holder: dict[str, SearchProfileService] = {}

    def _delete_roles_during_unit1(_: JobSearchRequest) -> None:
        for prof in svc_holder["svc"].list_profiles(active_only=False):
            svc_holder["svc"].delete_profile(prof.profile_id)

    collector = FakeCollector(on_collect=_delete_roles_during_unit1)
    orchestrator, repo, _ = _build_test_orchestrator(
        tmp_path, profiles=profiles, collector=collector
    )
    svc_holder["svc"] = orchestrator._profile_service
    mock_matcher = MagicMock()
    orchestrator._matching_engine = mock_matcher

    async def _run_slot() -> None:
        await orchestrator._run_slot_pipeline("slot-1200")

    asyncio.run(_run_slot())

    assert len(collector.calls) == 1
    assert orchestrator._stop_event.is_set() is True
    assert repo.get_jobs(limit=10) == []
    mock_matcher.run_batch.assert_not_called()
    logs = repo.get_recent_logs(limit=10)
    assert any("Scheduler stopped:" in str(log["message"]) for log in logs)


def test_stop_scheduler_signals_matching_engine_stop(tmp_path: Path) -> None:
    """Stopping scheduler invokes matching_engine.request_stop() if running."""
    orchestrator, _, _ = _build_test_orchestrator(tmp_path)
    mock_engine = MagicMock()
    mock_engine.is_running = True
    orchestrator._matching_engine = mock_engine

    async def _test() -> None:
        await orchestrator.start_scheduler()
        res = await orchestrator.stop_scheduler()
        assert res.active is False
        assert orchestrator._stop_event.is_set() is True
        mock_engine.request_stop.assert_called_once()

    asyncio.run(_test())


def test_run_now_fails_fast_if_no_resume_configured(tmp_path: Path) -> None:
    """Triggering collection without at least 1 resume raises HTTP 400."""
    profile = SearchProfile(
        name="Backend Roles",
        keywords_list=(SearchKeywords(keywords="Python, FastAPI"),),
        location="Bengaluru",
    )
    orchestrator, repo, resume_mgr = _build_test_orchestrator(
        tmp_path, profiles=(profile,), with_resume=False
    )
    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    res = client.post("/api/collect/run")
    assert res.status_code == 400
    assert "upload at least 1 valid markdown resume first" in res.json()["detail"]


def test_run_now_fails_fast_if_no_active_search_batches(tmp_path: Path) -> None:
    """When no active search profiles exist, run_collection raises HTTP 400."""
    orchestrator, repo, resume_mgr = _build_test_orchestrator(tmp_path)
    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    res = client.post("/api/collect/run")
    assert res.status_code == 400
    assert "No active search batches" in res.json()["detail"]


def test_run_now_respects_afternoon_blackout_window(tmp_path: Path) -> None:
    """Manual run inside 16:00 - 18:00 blackout is rejected with HTTP 403."""
    blackout_clock = datetime(2026, 11, 15, 16, 30, tzinfo=UTC)
    profile = SearchProfile(
        name="Backend Roles",
        keywords_list=(SearchKeywords(keywords="Python, FastAPI"),),
        location="Bengaluru",
    )
    orchestrator, repo, resume_mgr = _build_test_orchestrator(
        tmp_path, clock=blackout_clock, profiles=(profile,)
    )
    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    res = client.post("/api/collect/run")
    assert res.status_code == 403
    assert "afternoon blackout" in res.json()["detail"]


def test_run_now_allows_ignore_blackout_override(tmp_path: Path) -> None:
    """When ignore_blackout=true, manual crawl executes even during blackout."""
    blackout_clock = datetime(2026, 11, 15, 16, 30, tzinfo=UTC)
    profile = SearchProfile(
        name="Backend Roles",
        keywords_list=(SearchKeywords(keywords="Python, FastAPI"),),
        location="Bengaluru",
    )
    orchestrator, repo, resume_mgr = _build_test_orchestrator(
        tmp_path, clock=blackout_clock, profiles=(profile,)
    )
    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    res = client.post("/api/collect/run?ignore_blackout=true")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "COMPLETED"
    assert data["unique_jobs_saved"] == 1


def test_run_now_rejects_concurrent_triggers_with_409(tmp_path: Path) -> None:
    """Triggering run while one is in progress returns HTTP 409 Conflict."""
    profile = SearchProfile(
        name="AI Roles",
        keywords_list=(SearchKeywords(keywords="LLM, AI Engineer"),),
        location="Bengaluru",
    )
    orchestrator, repo, resume_mgr = _build_test_orchestrator(
        tmp_path, profiles=(profile,)
    )
    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    orchestrator._is_running = True
    try:
        res = client.post("/api/collect/run")
        assert res.status_code == 409
        assert "currently in progress" in res.json()["detail"]
    finally:
        orchestrator._is_running = False


def test_scheduler_lifecycle_in_async_context(tmp_path: Path) -> None:
    """Scheduler start/stop switch operates cleanly without duplicate loops."""
    orchestrator, _, _ = _build_test_orchestrator(tmp_path)

    async def _test() -> None:
        assert orchestrator.is_scheduler_active is False

        res_start = await orchestrator.start_scheduler()
        assert res_start.active is True
        assert orchestrator.is_scheduler_active is True

        res_dup = await orchestrator.start_scheduler()
        assert "already running" in res_dup.message

        res_stop = await orchestrator.stop_scheduler()
        assert res_stop.active is False
        assert orchestrator.is_scheduler_active is False

    asyncio.run(_test())


def test_get_discovered_jobs_endpoint_retrieves_saved_jobs(tmp_path: Path) -> None:
    """GET /api/jobs returns jobs saved in SQLite by the orchestrator."""
    profile = SearchProfile(
        name="Data Roles",
        keywords_list=(SearchKeywords(keywords="Python, SQL"),),
        location="Bengaluru",
    )
    orchestrator, repo, resume_mgr = _build_test_orchestrator(
        tmp_path, profiles=(profile,)
    )
    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    run_res = client.post("/api/collect/run?ignore_blackout=true")
    assert run_res.status_code == 200

    jobs_res = client.get("/api/jobs?limit=10")
    assert jobs_res.status_code == 200
    jobs = jobs_res.json()
    assert len(jobs) == 1
    assert jobs[0]["company"] == "Orchestrator Corp"
    assert jobs[0]["location"] == "Bengaluru"


def test_post_enrich_run_endpoint_enriches_pending_jobs(tmp_path: Path) -> None:
    """POST /api/enrich/run enriches pending jobs in background."""
    orchestrator, repo, resume_mgr = _build_test_orchestrator(tmp_path)
    url = "https://www.linkedin.com/jobs/view/endpoint-123"
    repo.save_jobs(
        [
            DiscoveredJobPosting(
                job_id=build_job_identifier(JobSourceName.LINKEDIN, url),
                source=JobSourceName.LINKEDIN,
                role="DevOps Engineer",
                company="Cloud Inc",
                location="Bengaluru",
                job_link=HttpUrl(url),
                collected_at=datetime.now(UTC),
                description=None,
            )
        ]
    )

    class DummyFetcher(JobDescriptionFetcher):
        def fetch_description(self, source: JobSourceName, job_link: str) -> str | None:
            return "Enriched via endpoint."

    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=DummyFetcher(),
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
    )
    orchestrator._enricher = enricher

    app = create_app(
        orchestrator=orchestrator, repository=repo, resume_manager=resume_mgr
    )
    client = TestClient(app)

    res = client.post("/api/enrich/run?limit=10")
    assert res.status_code == 200
    data = res.json()
    assert data["total_checked"] == 1
    assert data["enriched_count"] == 1

    jobs = repo.get_jobs(limit=10)
    assert jobs[0]["description"] == "Enriched via endpoint."


def test_orchestrator_slot_pipeline_persists_only_on_completion(tmp_path: Path) -> None:
    """Successful slot runs persist to SQLite; failed slot runs do not."""
    db_file = tmp_path / "jobhunt.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_path=db_file, storage_dir=tmp_path / "resumes")
    resume_mgr.save_resume(1, "Resume", "# Experience 8 years")
    profile_service = SearchProfileService(db_path=db_file)
    clock_dt = datetime(2026, 11, 15, 12, 5, tzinfo=UTC)
    store = SqliteSchedulerStateStore(db_file)

    orchestrator = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=InMemoryCollectionStateStore(),
            profile_service=profile_service,
            collectors=(FakeCollector(),),
            broadcaster=LogEventBroadcaster(),
            scheduler_state_store=store,
            clock=lambda: clock_dt,
            resume_manager=resume_mgr,
        )
    )

    # First run fails due to missing target profile -> slot must NOT be marked complete
    asyncio.run(orchestrator._run_slot_pipeline("2026-11-15:12:00"))
    assert store.load_state().last_completed_slot_id is None
    assert orchestrator._scheduler.state.is_running is False

    # Add profile -> run succeeds -> slot IS persisted cleanly
    profile_service.create_profile(
        SearchProfile(
            name="Backend Python",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
    )
    asyncio.run(orchestrator._run_slot_pipeline("2026-11-15:12:00"))
    loaded = store.load_state()
    assert loaded.last_completed_slot_id == "2026-11-15:12:00"
    assert loaded.last_run_at == clock_dt
    assert loaded.is_running is False
