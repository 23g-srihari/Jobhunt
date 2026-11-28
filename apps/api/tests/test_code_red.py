"""Tests for Code Red global scraper failure latch, non-triggers, and recovery."""

import asyncio
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.adapters.jobspy import (
    JobSpyPatchManager,
    PatchUpgradeResult,
    PatchUpgradeStatus,
)
from jobhunt_api.modules.collection.contracts import (
    CollectionError,
    CollectionErrorCategory,
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
    SearchKeywords,
    SearchProfile,
)
from jobhunt_api.modules.collection.job_source import JobDescriptionFetcher, JobSource
from jobhunt_api.modules.collection.observability import LogEventBroadcaster
from jobhunt_api.modules.collection.orchestrator import (
    BlackoutBlockedError,
    MasterCollectionOrchestrator,
    NoResumesConfiguredError,
    OrchestratorComponents,
)
from jobhunt_api.modules.collection.planning import (
    InMemoryCollectionStateStore,
    SearchUnitState,
)
from jobhunt_api.modules.collection.planning.state.transitions import (
    clear_source_quarantine,
)
from jobhunt_api.modules.collection.profiles.service import SearchProfileService
from jobhunt_api.modules.collection.runners import (
    EnricherPacing,
    JobDescriptionEnricher,
)
from jobhunt_api.modules.collection.storage import JobHuntRepository, init_database
from jobhunt_api.modules.resumes import ResumeStorageManager


class _FailingCollector(JobSource):
    """Test collector emitting structural errors, throttles, or crashes."""

    def __init__(
        self,
        source: JobSourceName,
        *,
        error_msg: str | None = None,
        throttled: bool = False,
        crash: bool = False,
    ) -> None:
        self._source = source
        self._error_msg = error_msg
        self._throttled = throttled
        self._crash = crash

    @property
    def source_name(self) -> JobSourceName:
        return self._source

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        if self._crash:
            raise RuntimeError("JobSpy DOM crash")
        if self._error_msg:
            category = (
                CollectionErrorCategory.RATE_LIMITED
                if self._throttled
                else CollectionErrorCategory.PROVIDER_ERROR
            )
            return JobCollectionResult(
                jobs=(),
                errors=(
                    CollectionError(
                        category=category,
                        message=self._error_msg,
                        retryable=self._throttled,
                    ),
                ),
            )
        return JobCollectionResult(jobs=(), errors=())


class _DummyFetcher(JobDescriptionFetcher):
    """Minimal description fetcher returning static HTML text."""

    def fetch_description(self, source: JobSourceName, job_link: str) -> str | None:
        return f"Description from {source.value}: {job_link}"


def _build_env(
    tmp_path: Path,
    collectors: tuple[JobSource, ...],
    *,
    matching_engine: object | None = None,
    clock_dt: datetime | None = None,
    with_seed_data: bool = True,
) -> tuple[
    MasterCollectionOrchestrator,
    JobHuntRepository,
    InMemoryCollectionStateStore,
    LogEventBroadcaster,
]:
    db_path = tmp_path / "jobhunt.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    state_store = InMemoryCollectionStateStore()
    broadcaster = LogEventBroadcaster()
    profile_service = SearchProfileService(db_path=db_path)
    resume_mgr = ResumeStorageManager(db_path=db_path, storage_dir=tmp_path / "resumes")
    if with_seed_data:
        resume_mgr.save_resume(1, "Backend Resume", "# 5 years Python FastAPI")
        profile_service.create_profile(
            SearchProfile(
                name="Backend Python",
                keywords_list=(SearchKeywords(keywords="Python, FastAPI"),),
                location="Bengaluru",
            )
        )
    eval_dt = clock_dt or datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
    orch = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=state_store,
            profile_service=profile_service,
            collectors=collectors,
            broadcaster=broadcaster,
            matching_engine=matching_engine,
            resume_manager=resume_mgr,
            clock=lambda: eval_dt,
        )
    )
    return repo_and_orch(orch, repo, state_store, broadcaster)


def repo_and_orch(
    orch: MasterCollectionOrchestrator,
    repo: JobHuntRepository,
    state_store: InMemoryCollectionStateStore,
    broadcaster: LogEventBroadcaster,
) -> tuple[
    MasterCollectionOrchestrator,
    JobHuntRepository,
    InMemoryCollectionStateStore,
    LogEventBroadcaster,
]:
    return orch, repo, state_store, broadcaster


def test_code_red_triggers_on_all_boards_structural_failure(
    tmp_path: Path,
) -> None:
    """All-board structural failures latch Code Red, log to SQLite, and clear."""
    collectors = (
        _FailingCollector(
            JobSourceName.LINKEDIN, error_msg="HTML card selector broken"
        ),
        _FailingCollector(JobSourceName.INDEED, error_msg="Captcha / DOM mismatch"),
    )
    orch, repo, state_store, broadcaster = _build_env(tmp_path, collectors)
    asyncio.run(orch.run_collection(ignore_blackout=True))

    status = repo.get_code_red_status()
    assert status.active is True
    assert set(status.sources) == {"linkedin", "indeed"}
    assert "Scraper Failed" in status.title
    assert broadcaster.get_history(source="CODE_RED")
    assert any(
        log["source"] == "CODE_RED" and log["level"] == "ERROR"
        for log in repo.get_recent_logs(limit=50)
    )

    app = create_app(
        orchestrator=orch,
        repository=repo,
        collection_state_store=state_store,
        log_broadcaster=broadcaster,
    )
    client = TestClient(app)
    get_res = client.get("/api/system/code-red")
    assert get_res.status_code == 200
    assert get_res.json()["active"] is True

    ack_res = client.post("/api/system/code-red/acknowledge")
    assert ack_res.status_code == 200
    assert ack_res.json()["active"] is False
    assert repo.get_code_red_status().active is False
    assert any(
        log["source"] == "CODE_RED" and log["level"] == "INFO"
        for log in repo.get_recent_logs(limit=50)
    )

    test_res = client.post("/api/system/code-red/test")
    assert test_res.status_code == 200
    assert test_res.json()["active"] is True
    assert test_res.json()["sources"] == ["linkedin"]

    ack_again = client.post("/api/system/code-red/stop")
    assert ack_again.status_code == 200
    assert ack_again.json()["active"] is False


def test_code_red_triggers_on_quarantine_and_clears_on_stop_or_patch_verify(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """3x structural failure quarantines board -> Code Red; patch verify clears it."""
    collectors = (
        _FailingCollector(JobSourceName.LINKEDIN, error_msg="DOM selector broken"),
        _FailingCollector(JobSourceName.INDEED),
    )
    orch, repo, state_store, broadcaster = _build_env(tmp_path, collectors)

    for _ in range(3):
        asyncio.run(orch.run_collection(ignore_blackout=True))

    status = repo.get_code_red_status()
    assert status.active is True
    assert "linkedin" in status.sources
    assert "Quarantined" in status.title

    app = create_app(
        orchestrator=orch,
        repository=repo,
        collection_state_store=state_store,
        collectors=collectors,
        log_broadcaster=broadcaster,
    )
    client = TestClient(app)

    stop_res = client.post("/api/system/code-red/stop")
    assert stop_res.status_code == 200
    assert stop_res.json()["active"] is False

    repo.trigger_code_red(
        title="Code Red: Quarantine", message="LinkedIn broken", sources=("linkedin",)
    )
    state_store.save_state(
        SearchUnitState(
            unit_id="a" * 64,
            source_failures={JobSourceName.LINKEDIN: 3},
            quarantined_sources={JobSourceName.LINKEDIN: "Broken DOM"},
        )
    )

    def _fake_upgrade(
        self: JobSpyPatchManager,
        *,
        source: JobSourceName | None = None,
        force_probe: bool = False,
    ) -> PatchUpgradeResult:
        for state in self._state_store.list_states():
            if JobSourceName.LINKEDIN in state.quarantined_sources:
                self._state_store.save_state(
                    clear_source_quarantine(state, source=JobSourceName.LINKEDIN)
                )
        return PatchUpgradeResult(
            status=PatchUpgradeStatus.PATCH_VERIFIED,
            previous_version="1.4.1",
            current_version="1.4.2",
            source=source,
            quarantine_cleared=True,
            units_unquarantined=1,
            message="LinkedIn verified cleanly on v1.4.2.",
        )

    monkeypatch.setattr(JobSpyPatchManager, "upgrade_and_verify", _fake_upgrade)
    verify_res = client.post(
        "/api/collect/sources/upgrade-and-verify", json={"source": "linkedin"}
    )
    assert verify_res.status_code == 200
    assert repo.get_code_red_status().active is False


def test_code_red_ignores_throttles_ai_errors_preconditions_and_blackout(
    tmp_path: Path,
) -> None:
    """429 throttles, AI errors, missing setup, blackouts, and stop stay calm."""
    throttled_collectors = (
        _FailingCollector(
            JobSourceName.LINKEDIN, error_msg="HTTP 429 rate limit", throttled=True
        ),
        _FailingCollector(
            JobSourceName.INDEED, error_msg="HTTP 429 rate limit", throttled=True
        ),
    )

    class _CrashingMatcher:
        is_running = False

        async def run_batch(self) -> None:
            raise RuntimeError("OpenRouter 401 Invalid API Key")

    orch, repo, _, _ = _build_env(
        tmp_path,
        throttled_collectors,
        matching_engine=_CrashingMatcher(),
        clock_dt=datetime(2026, 11, 20, 16, 30, tzinfo=UTC),
    )

    with pytest.raises(BlackoutBlockedError):
        asyncio.run(orch.run_collection(ignore_blackout=False))
    assert repo.get_code_red_status().active is False

    asyncio.run(orch.run_collection(ignore_blackout=True))
    assert repo.get_code_red_status().active is False

    asyncio.run(orch.run_matching())
    assert repo.get_code_red_status().active is False

    empty_dir = tmp_path / "empty"
    orch_empty, repo_empty, _, _ = _build_env(
        empty_dir, throttled_collectors, with_seed_data=False
    )
    with pytest.raises(NoResumesConfiguredError):
        asyncio.run(orch_empty.run_collection(ignore_blackout=True))
    assert repo_empty.get_code_red_status().active is False

    asyncio.run(orch.stop_scheduler())
    assert repo.get_code_red_status().active is False


def test_code_red_triggers_on_unhandled_enrichment_scraper_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unhandled crash inside description scraper stage latches and logs Code Red."""
    from pydantic import HttpUrl

    from jobhunt_api.modules.collection.contracts import (
        DiscoveredJobPosting,
        build_job_identifier,
    )

    db_path = tmp_path / "jobhunt.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    broadcaster = LogEventBroadcaster()
    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=_DummyFetcher(),
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
        broadcaster=broadcaster,
    )
    url = "https://www.linkedin.com/jobs/view/999"
    repo.save_jobs(
        (
            DiscoveredJobPosting(
                job_id=build_job_identifier(JobSourceName.LINKEDIN, url),
                source=JobSourceName.LINKEDIN,
                company="Acme",
                role="Python Engineer",
                location="Bengaluru",
                job_link=HttpUrl(url),
                date_posted=date(2026, 11, 20),
                description=None,
                is_remote=False,
                collected_at=datetime(2026, 11, 20, 12, 0, tzinfo=UTC),
            ),
        )
    )
    orch = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=InMemoryCollectionStateStore(),
            profile_service=SearchProfileService(db_path=db_path),
            collectors=(),
            broadcaster=broadcaster,
            enricher=enricher,
        )
    )

    def _boom(*_a: object, **_kw: object) -> object:
        raise RuntimeError("Browser/HTTP transport fatal error")

    monkeypatch.setattr(orch._enricher, "enrich_pending_jobs", _boom)
    with pytest.raises(RuntimeError):
        asyncio.run(orch.run_enrichment(enforce_preconditions=False))

    status = repo.get_code_red_status()
    assert status.active is True
    assert "Description Scraper Failed" in status.title
    assert any(
        log["source"] == "CODE_RED" and log["level"] == "ERROR"
        for log in repo.get_recent_logs(limit=20)
    )
