"""Tests for SQLite notifications, 7-day purge, PyPI checks, and pipeline alerts."""

import asyncio
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
from pydantic import HttpUrl

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.adapters.jobspy.pypi_check import (
    JobSpyUpdateCheck,
    check_jobspy_update,
)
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
from jobhunt_api.modules.collection.orchestrator.validators import to_search_profile
from jobhunt_api.modules.collection.planning import (
    CollectionPlanner,
    InMemoryCollectionStateStore,
    SearchUnitState,
)
from jobhunt_api.modules.collection.profiles.service import SearchProfileService
from jobhunt_api.modules.collection.runners import (
    EnricherPacing,
    JobDescriptionEnricher,
)
from jobhunt_api.modules.collection.scheduler import BoundedCollectionScheduler
from jobhunt_api.modules.collection.storage import (
    JobHuntRepository,
    NotificationInput,
    init_database,
)
from jobhunt_api.modules.collection.storage.maintenance import run_startup_maintenance
from jobhunt_api.modules.resumes import ResumeStorageManager


class _OkCollector(JobSource):
    def __init__(self, source: JobSourceName) -> None:
        self._source = source

    @property
    def source_name(self) -> JobSourceName:
        return self._source

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        url = f"https://example.com/{self._source.value}/job-1"
        job = DiscoveredJobPosting(
            job_id=build_job_identifier(self._source, url),
            source=self._source,
            company="Notify Corp",
            role=search_request.role,
            location=search_request.location,
            job_link=HttpUrl(url),
            description="Full description text for testing notifications.",
            collected_at=datetime.now(UTC),
        )
        return JobCollectionResult(jobs=(job,))


class _BrokenCollector(JobSource):
    def __init__(self, source: JobSourceName) -> None:
        self._source = source

    @property
    def source_name(self) -> JobSourceName:
        return self._source

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        return JobCollectionResult(
            errors=(
                CollectionError(
                    category=CollectionErrorCategory.PROVIDER_ERROR,
                    message="HTML selector changed",
                ),
            )
        )


class _DummyFetcher(JobDescriptionFetcher):
    def fetch_description(self, source: JobSourceName, job_link: str) -> str | None:
        return f"Fetched description for {source.value}: {job_link}"


def _build_env(
    tmp_path: Path,
    *,
    failing_source: JobSourceName | None = None,
    matcher_error: Exception | None = None,
) -> tuple[
    MasterCollectionOrchestrator,
    JobHuntRepository,
    InMemoryCollectionStateStore,
    ResumeStorageManager,
]:
    db_file = tmp_path / "notif_test.db"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    state_store = InMemoryCollectionStateStore()
    resume_mgr = ResumeStorageManager(db_path=db_file, storage_dir=tmp_path / "resumes")
    resume_mgr.save_resume(1, "Backend Resume", "# 5 years Python backend")

    profile_service = SearchProfileService(db_path=db_file)
    profile_service.create_profile(
        SearchProfile(
            name="Backend Python",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
    )

    collectors = tuple(
        _BrokenCollector(src) if src == failing_source else _OkCollector(src)
        for src in JobSourceName
    )
    eval_dt = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
    broadcaster = LogEventBroadcaster()
    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=_DummyFetcher(),
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
        broadcaster=broadcaster,
    )
    mock_matcher = MagicMock()
    mock_matcher.is_running = False
    mock_matcher.run_batch = (
        AsyncMock(side_effect=matcher_error)
        if matcher_error is not None
        else AsyncMock(return_value=None)
    )

    orchestrator = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=state_store,
            profile_service=profile_service,
            collectors=collectors,
            broadcaster=broadcaster,
            scheduler=BoundedCollectionScheduler(clock=lambda: eval_dt),
            enricher=enricher,
            matching_engine=mock_matcher,
            resume_manager=resume_mgr,
            clock=lambda: eval_dt,
        )
    )
    return orchestrator, repo, state_store, resume_mgr


def test_notification_crud_dedupe_and_seven_day_purge(tmp_path: Path) -> None:
    """SQLite notifications support CRUD, dedupe keys, and 7-day retention purge."""
    db_path = tmp_path / "notifications.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)

    now = datetime.now(UTC)
    eight_days_ago = now - timedelta(days=8)
    six_days_ago = now - timedelta(days=6)

    old_n = repo.add_notification(
        NotificationInput(
            title="Expired Event",
            message="Should be purged",
            notif_type="sync",
            created_at=eight_days_ago,
        )
    )
    fresh_n = repo.add_notification(
        NotificationInput(
            title="Recent Event",
            message="Should survive 7-day purge",
            notif_type="crawl",
            action_route="/jobs",
            created_at=six_days_ago,
        )
    )
    assert old_n is not None and fresh_n is not None

    # Startup maintenance (20d jobs/logs, 7d notifications) removes only 8-day item
    run_startup_maintenance(db_path, retention_days=20)
    items, unread = repo.list_notifications()
    assert len(items) == 1
    assert items[0].id == fresh_n.id
    assert unread == 1

    # Dedupe key prevents duplicate inserts while present
    d1 = repo.add_notification(
        NotificationInput(
            title="Patch Available",
            message="v1.9.0",
            notif_type="sync",
            dedupe_key="jobspy-patch-1.9.0",
        )
    )
    d2 = repo.add_notification(
        NotificationInput(
            title="Patch Available",
            message="v1.9.0",
            notif_type="sync",
            dedupe_key="jobspy-patch-1.9.0",
        )
    )
    assert d1 is not None and d2 is None

    # API routes CRUD lifecycle
    client = TestClient(create_app(repository=repo))
    res_list = client.get("/api/notifications")
    assert res_list.status_code == HTTPStatus.OK
    body = res_list.json()
    assert body["retention_days"] == 7
    assert body["unread_count"] == 2
    assert len(body["notifications"]) == 2

    assert (
        client.post(f"/api/notifications/{fresh_n.id}/read").status_code
        == HTTPStatus.OK
    )
    assert client.get("/api/notifications").json()["unread_count"] == 1

    assert client.post("/api/notifications/read-all").json()["updated"] == 1
    assert client.get("/api/notifications").json()["unread_count"] == 0

    assert (
        client.delete(f"/api/notifications/{fresh_n.id}").status_code == HTTPStatus.OK
    )
    assert (
        client.delete("/api/notifications/nonexistent").status_code
        == HTTPStatus.NOT_FOUND
    )
    assert client.delete("/api/notifications").json()["deleted"] == 1
    assert client.get("/api/notifications").json()["notifications"] == []


def test_jobspy_pypi_check_notify_only_and_deduplicated(tmp_path: Path) -> None:
    """Read-only PyPI check notifies once on newer version and stays silent offline."""
    offline = check_jobspy_update(
        version_provider=lambda: "1.4.1",
        pypi_fetcher=lambda: None,
    )
    assert offline.checked is False
    assert offline.update_available is False

    same = check_jobspy_update(
        version_provider=lambda: "1.4.1",
        pypi_fetcher=lambda: "1.4.1",
    )
    assert same.checked is True
    assert same.update_available is False

    db_path = tmp_path / "pypi_check.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    app = create_app(repository=repo)
    app.state.jobspy_update_checker = lambda: JobSpyUpdateCheck(
        installed_version="1.4.1",
        latest_version="1.9.0",
        update_available=True,
        checked=True,
        message="New python-jobspy v1.9.0 available on PyPI (installed v1.4.1).",
    )
    client = TestClient(app)

    first = client.post("/api/collect/sources/check-update").json()
    assert first["update_available"] is True
    assert first["notified"] is True

    second = client.post("/api/collect/sources/check-update").json()
    assert second["notified"] is False

    items, _ = repo.list_notifications()
    assert len(items) == 1
    assert "v1.9.0" in items[0].message
    assert items[0].action_route == "/settings"


def test_bootstrap_and_incremental_slot_summary_notifications(tmp_path: Path) -> None:
    """Bootstrap start/complete and incremental slot summary save clean alerts."""
    orch, repo, _, _ = _build_env(tmp_path)

    async def _run() -> None:
        await orch.start_bootstrap_run(results_wanted=5)
        assert orch._bootstrap_task is not None
        await orch._bootstrap_task
        await orch._run_slot_pipeline("12:00")

    asyncio.run(_run())

    items, _ = repo.list_notifications()
    titles = [item.title for item in items]
    assert "Bootstrap Crawl Started" in titles
    assert "Bootstrap Crawl Complete" in titles
    assert "Incremental Slot 12:00 Complete" in titles
    assert not any("Started" in t and "12:00" in t for t in titles)

    slot_item = next(i for i in items if i.title == "Incremental Slot 12:00 Complete")
    assert "new jobs saved" in slot_item.message
    assert "duplicates skipped" in slot_item.message
    assert slot_item.action_route == "/jobs"


def test_quarantine_and_ai_matcher_error_notifications(tmp_path: Path) -> None:
    """Quarantined source and AI matching failures emit warning/error alerts."""
    orch, repo, state_store, _ = _build_env(
        tmp_path,
        failing_source=JobSourceName.NAUKRI,
        matcher_error=RuntimeError("OpenRouter rate limit 429"),
    )
    plan = orch._profile_service.list_profiles(active_only=True)
    assert len(plan) == 1
    planned = CollectionPlanner(state_store).plan((to_search_profile(plan[0]),))
    unit_id = planned.units[0].unit.unit_id
    state_store.save_state(
        SearchUnitState(
            unit_id=unit_id,
            source_failures={JobSourceName.NAUKRI: 2},
        )
    )

    async def _run() -> None:
        await orch.run_collection(ignore_blackout=True, results_wanted=5)
        await orch.run_matching()

    asyncio.run(_run())

    items, _ = repo.list_notifications()
    titles = [item.title for item in items]
    assert "Naukri Board Quarantined" in titles
    assert "AI Matching Error" in titles

    quarantine_item = next(i for i in items if i.title == "Naukri Board Quarantined")
    assert quarantine_item.type == "warning"
    assert quarantine_item.action_route == "/settings"

    ai_item = next(i for i in items if i.title == "AI Matching Error")
    assert ai_item.type == "error"
    assert "OpenRouter rate limit 429" in ai_item.message
