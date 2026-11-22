"""Automated tests for master orchestrator switch, concurrency lock, and routes."""

import asyncio
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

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
from jobhunt_api.modules.collection.scheduler import BoundedCollectionScheduler
from jobhunt_api.modules.collection.storage import JobHuntRepository, init_database
from jobhunt_api.modules.resumes import ResumeStorageManager


class FakeCollector(JobSource):
    """Stub collector producing predictable jobs for orchestration tests."""

    def __init__(self, source_name: JobSourceName = JobSourceName.LINKEDIN) -> None:
        self._source_name = source_name

    @property
    def source_name(self) -> JobSourceName:
        return self._source_name

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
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
    profile_service = SearchProfileService()
    for profile in profiles:
        profile_service.create_profile(profile)

    def eval_clock() -> datetime:
        return clock or datetime(2026, 11, 15, 12, 0, tzinfo=UTC)

    broadcaster = LogEventBroadcaster()
    collector = FakeCollector()

    orchestrator = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=state_store,
            profile_service=profile_service,
            collectors=(collector,),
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
