"""Tests for guided onboarding readiness and async 15-day bootstrap workflow."""

import asyncio
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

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
from jobhunt_api.modules.matching import MatchingSettingsManager, MatchingSettingsUpdate
from jobhunt_api.modules.resumes import ResumeStorageManager


class _BoardCollector(JobSource):
    """Predictable multi-board collector for bootstrap pipeline tests."""

    def __init__(self, source: JobSourceName, on_collect: object | None = None) -> None:
        self._source = source
        self._on_collect = on_collect
        self.hours_requested: list[int | None] = []

    @property
    def source_name(self) -> JobSourceName:
        return self._source

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        self.hours_requested.append(search_request.hours_old)
        if callable(self._on_collect):
            self._on_collect(search_request)
        url = f"https://example.com/{self._source.value}/{search_request.role[:6]}"
        posting = DiscoveredJobPosting(
            job_id=build_job_identifier(self._source, url),
            source=self._source,
            company="Bootstrap Labs",
            role=search_request.role,
            location=search_request.location,
            job_link=HttpUrl(url),
            date_posted=date(2026, 11, 20),
            description=None,
            is_remote=False,
            collected_at=datetime.now(UTC),
        )
        return JobCollectionResult(jobs=(posting,), errors=(), warnings=())


class _DummyFetcher(JobDescriptionFetcher):
    """Minimal description fetcher used during bootstrap enrichment phase."""

    def fetch_description(self, source: JobSourceName, job_link: str) -> str | None:
        return f"Full description from {source.value}: {job_link}"


def _build_bootstrap_env(
    tmp_path: Path,
    *,
    clock_dt: datetime | None = None,
    on_collect: object | None = None,
    with_ai_key: bool = False,
) -> tuple[
    MasterCollectionOrchestrator,
    JobHuntRepository,
    ResumeStorageManager,
    MatchingSettingsManager,
    list[_BoardCollector],
    MagicMock,
]:
    db_file = tmp_path / "jobhunt.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_path=db_file, storage_dir=tmp_path / "resumes")
    settings_mgr = MatchingSettingsManager(settings_path=tmp_path / "matching.json")
    if with_ai_key:
        settings_mgr.update_settings(
            MatchingSettingsUpdate(openrouter_api_key="sk-or-test")
        )

    collectors = [
        _BoardCollector(JobSourceName.LINKEDIN, on_collect=on_collect),
        _BoardCollector(JobSourceName.INDEED),
        _BoardCollector(JobSourceName.NAUKRI),
    ]
    eval_dt = clock_dt or datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
    broadcaster = LogEventBroadcaster()
    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=_DummyFetcher(),
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
        broadcaster=broadcaster,
    )
    mock_matcher = MagicMock()
    mock_matcher.is_running = False
    mock_matcher.run_batch = AsyncMock(return_value=None)

    orchestrator = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=InMemoryCollectionStateStore(),
            profile_service=SearchProfileService(db_path=db_file),
            collectors=tuple(collectors),
            broadcaster=broadcaster,
            scheduler=BoundedCollectionScheduler(clock=lambda: eval_dt),
            enricher=enricher,
            matching_engine=mock_matcher,
            resume_manager=resume_mgr,
            clock=lambda: eval_dt,
        )
    )
    return orchestrator, repo, resume_mgr, settings_mgr, collectors, mock_matcher


def test_readiness_reports_ai_key_and_unit_bootstrap_counts(tmp_path: Path) -> None:
    """Readiness reports setup status, AI key presence, and new-role progress."""
    orch, repo, resume_mgr, settings_mgr, _, _ = _build_bootstrap_env(
        tmp_path, with_ai_key=False
    )
    app = create_app(
        orchestrator=orch,
        repository=repo,
        resume_manager=resume_mgr,
        matching_settings_manager=settings_mgr,
    )
    client = TestClient(app)

    r0 = client.get("/api/system/readiness").json()
    assert r0["can_start"] is False
    assert r0["has_ai_key"] is False
    assert r0["total_units"] == 0
    assert r0["bootstrapped_units"] == 0
    assert r0["pending_bootstrap_units"] == 0
    assert r0["is_bootstrap_complete"] is False

    resume_mgr.save_resume(1, "Backend Resume", "# 6 years Python")
    orch._profile_service.create_profile(
        SearchProfile(
            name="Backend Role",
            keywords_list=(SearchKeywords(keywords="Python, FastAPI"),),
            location="Bengaluru",
        )
    )
    settings_mgr.update_settings(
        MatchingSettingsUpdate(openrouter_api_key="sk-or-live")
    )

    r1 = client.get("/api/system/readiness").json()
    assert r1["can_start"] is True
    assert r1["has_ai_key"] is True
    assert r1["total_units"] == 1
    assert r1["bootstrapped_units"] == 0
    assert r1["pending_bootstrap_units"] == 1
    assert r1["is_bootstrap_complete"] is False


def test_bootstrap_runs_full_pipeline_even_during_blackout(tmp_path: Path) -> None:
    """Bootstrap runs 15d crawl -> enrich -> match bypassing quiet blackout."""
    blackout_dt = datetime(2026, 11, 20, 16, 30, tzinfo=UTC)
    orch, repo, resume_mgr, settings_mgr, collectors, mock_matcher = (
        _build_bootstrap_env(tmp_path, clock_dt=blackout_dt, with_ai_key=True)
    )
    resume_mgr.save_resume(1, "Primary Resume", "# 8 years Python Backend")
    orch._profile_service.create_profile(
        SearchProfile(
            name="Backend Python",
            keywords_list=(SearchKeywords(keywords="Python, Django"),),
            location="Bengaluru",
        )
    )

    async def _run_and_verify() -> None:
        res = await orch.start_bootstrap_run(results_wanted=15)
        assert res.is_running is True
        assert res.active_mode == "BOOTSTRAP"
        assert res.active_phase == "CRAWLING"
        assert orch._bootstrap_task is not None
        await orch._bootstrap_task

    asyncio.run(_run_and_verify())

    assert orch.is_running is False
    assert orch.active_phase == "IDLE"
    assert orch.active_mode == "NONE"
    assert orch.is_bootstrap_complete is True
    assert all(360 in c.hours_requested for c in collectors)

    jobs = repo.get_jobs(limit=10)
    assert len(jobs) == 3
    assert all(str(j["description"]).startswith("Full description from") for j in jobs)
    mock_matcher.run_batch.assert_awaited_once()

    # Adding a second target role later drops is_bootstrap_complete back to False
    orch._profile_service.create_profile(
        SearchProfile(
            name="Platform Go",
            keywords_list=(SearchKeywords(keywords="Go, Kubernetes"),),
            location="Remote",
        )
    )
    summary = orch.get_bootstrap_summary()
    assert summary.total_units == 2
    assert summary.bootstrapped_units == 1
    assert summary.pending_bootstrap_units == 1
    assert summary.is_bootstrap_complete is False

    app = create_app(
        orchestrator=orch,
        repository=repo,
        resume_manager=resume_mgr,
        matching_settings_manager=settings_mgr,
    )
    client = TestClient(app)
    r_ready = client.get("/api/system/readiness").json()
    assert r_ready["total_units"] == 2
    assert r_ready["bootstrapped_units"] == 1
    assert r_ready["pending_bootstrap_units"] == 1
    assert r_ready["is_bootstrap_complete"] is False


def test_bootstrap_endpoint_returns_202_and_blocks_conflicts(tmp_path: Path) -> None:
    """POST /api/collect/bootstrap enforces readiness and rejects 409 conflicts."""
    orch, repo, resume_mgr, settings_mgr, _, _ = _build_bootstrap_env(tmp_path)
    app = create_app(
        orchestrator=orch,
        repository=repo,
        resume_manager=resume_mgr,
        matching_settings_manager=settings_mgr,
    )
    client = TestClient(app)

    assert client.post("/api/collect/bootstrap").status_code == 400

    resume_mgr.save_resume(1, "Resume", "# Experience")
    orch._profile_service.create_profile(
        SearchProfile(
            name="Role",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
    )

    orch._is_running = True
    try:
        r_busy = client.post("/api/collect/bootstrap")
        assert r_busy.status_code == 409
    finally:
        orch._is_running = False

    r_ok = client.post("/api/collect/bootstrap")
    assert r_ok.status_code == 202
    payload = r_ok.json()
    assert payload["active_mode"] in ("BOOTSTRAP", "NONE")


def test_bootstrap_stop_halts_before_enrichment_and_matching(tmp_path: Path) -> None:
    """Stopping during bootstrap crawl skips enrichment & AI matching cleanly."""
    holder: dict[str, MasterCollectionOrchestrator] = {}

    def _trigger_stop(_req: JobSearchRequest) -> None:
        holder["orch"]._stop_event.set()

    orch, repo, resume_mgr, _, _, mock_matcher = _build_bootstrap_env(
        tmp_path, on_collect=_trigger_stop
    )
    holder["orch"] = orch
    resume_mgr.save_resume(1, "Resume", "# Python")
    orch._profile_service.create_profile(
        SearchProfile(
            name="Role 1",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
    )
    orch._profile_service.create_profile(
        SearchProfile(
            name="Role 2",
            keywords_list=(SearchKeywords(keywords="FastAPI"),),
            location="Pune",
        )
    )

    async def _run_and_halt() -> None:
        await orch.start_bootstrap_run()
        assert orch._bootstrap_task is not None
        await orch._bootstrap_task

    asyncio.run(_run_and_halt())

    assert orch.is_running is False
    assert orch.active_phase == "IDLE"
    assert orch.active_mode == "NONE"
    mock_matcher.run_batch.assert_not_awaited()
    logs = repo.get_recent_logs(limit=20)
    assert any("halted" in str(item["message"]).lower() for item in logs)
