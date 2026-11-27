"""Edge-case tests for SQLite notifications, PyPI checks, and orchestrator alerts."""

import asyncio
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.adapters.jobspy import (
    PatchUpgradeResult,
    PatchUpgradeStatus,
)
from jobhunt_api.modules.collection.adapters.jobspy.pypi_check import (
    JobSpyUpdateCheck,
    check_jobspy_update,
    is_newer_version,
)
from jobhunt_api.modules.collection.contracts import (
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
    SearchKeywords,
    SearchProfile,
)
from jobhunt_api.modules.collection.job_source import JobSource
from jobhunt_api.modules.collection.observability import LogEventBroadcaster
from jobhunt_api.modules.collection.orchestrator import (
    MasterCollectionOrchestrator,
    OrchestratorComponents,
)
from jobhunt_api.modules.collection.orchestrator.models import NoResumesConfiguredError
from jobhunt_api.modules.collection.orchestrator.notifier import push_notification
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
from jobhunt_api.modules.resumes import ResumeStorageManager
from tests.test_notifications import _BrokenCollector, _DummyFetcher, _OkCollector


class _ExplodingCollector(JobSource):
    def __init__(self, source: JobSourceName) -> None:
        self._source = source

    @property
    def source_name(self) -> JobSourceName:
        return self._source

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        raise RuntimeError(f"Unexpected crash in {self._source.value}")


def _make_orchestrator(
    tmp_path: Path,
    *,
    with_resume: bool = True,
    failing_source: JobSourceName | None = None,
    exploding_source: JobSourceName | None = None,
) -> tuple[
    MasterCollectionOrchestrator,
    JobHuntRepository,
    InMemoryCollectionStateStore,
    ResumeStorageManager,
]:
    db_path = tmp_path / "edge_notif.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    state_store = InMemoryCollectionStateStore()
    resume_mgr = ResumeStorageManager(db_path=db_path, storage_dir=tmp_path / "resumes")
    if with_resume:
        resume_mgr.save_resume(1, "Backend Resume", "# 5 years Python backend")

    profile_service = SearchProfileService(db_path=db_path)
    profile_service.create_profile(
        SearchProfile(
            name="Backend Python",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
    )

    def _build_collector(src: JobSourceName) -> JobSource:
        if src == exploding_source:
            return _ExplodingCollector(src)
        if src == failing_source:
            return _BrokenCollector(src)
        return _OkCollector(src)

    collectors = tuple(_build_collector(src) for src in JobSourceName)
    eval_dt = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
    broadcaster = LogEventBroadcaster()
    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=_DummyFetcher(),
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
        broadcaster=broadcaster,
    )
    orch = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=state_store,
            profile_service=profile_service,
            collectors=collectors,
            broadcaster=broadcaster,
            scheduler=BoundedCollectionScheduler(clock=lambda: eval_dt),
            enricher=enricher,
            resume_manager=resume_mgr,
            clock=lambda: eval_dt,
        )
    )
    return orch, repo, state_store, resume_mgr


def test_seven_day_boundary_dedupe_reuse_and_type_normalization(
    tmp_path: Path,
) -> None:
    """7-day boundary is enforced cleanly and expired dedupe keys become reusable."""
    db_path = tmp_path / "boundary.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    now = datetime.now(UTC)

    expired = repo.add_notification(
        NotificationInput(
            title="Just Expired",
            message="7d + 5m old",
            notif_type="sync",
            dedupe_key="reusable-key",
            created_at=now - timedelta(days=7, minutes=5),
        )
    )
    borderline_kept = repo.add_notification(
        NotificationInput(
            title="Borderline Kept",
            message="6d 23h 55m old",
            notif_type="  CRAWL ",
            created_at=now - timedelta(days=6, hours=23, minutes=55),
        )
    )
    unknown_type = repo.add_notification(
        NotificationInput(
            title="Unknown Category",
            message="Falls back to system",
            notif_type="custom_weird_type",
            created_at=now,
        )
    )
    assert expired is not None
    assert borderline_kept is not None and borderline_kept.type == "crawl"
    assert unknown_type is not None and unknown_type.type == "system"

    items, unread = repo.list_notifications()
    ids = {i.id for i in items}
    assert expired.id not in ids
    assert borderline_kept.id in ids
    assert unknown_type.id in ids
    assert unread == 2

    # Expired dedupe key can now be re-inserted cleanly
    reinserted = repo.add_notification(
        NotificationInput(
            title="Reinserted After Purge",
            message="Same dedupe key allowed after expiry",
            notif_type="sync",
            dedupe_key="reusable-key",
        )
    )
    assert reinserted is not None

    # Null dedupe keys allow multiple independent entries
    n1 = repo.add_notification(NotificationInput(title="Slot", message="First"))
    n2 = repo.add_notification(NotificationInput(title="Slot", message="Second"))
    assert n1 is not None and n2 is not None and n1.id != n2.id


def test_notification_api_pagination_validation_and_idempotency(
    tmp_path: Path,
) -> None:
    """API enforces limit bounds, returns accurate unread count, and handles 404s."""
    db_path = tmp_path / "api_edges.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    created_ids: list[str] = []
    for idx in range(5):
        rec = repo.add_notification(
            NotificationInput(
                title=f"Event {idx}",
                message=f"Body {idx}",
                notif_type="crawl",
            )
        )
        assert rec is not None
        created_ids.append(rec.id)

    client = TestClient(create_app(repository=repo))

    # Limit bounds validation
    assert (
        client.get("/api/notifications?limit=0").status_code
        == HTTPStatus.UNPROCESSABLE_ENTITY
    )
    assert (
        client.get("/api/notifications?limit=201").status_code
        == HTTPStatus.UNPROCESSABLE_ENTITY
    )

    # Limit smaller than unread total preserves accurate unread_count
    page = client.get("/api/notifications?limit=2").json()
    assert len(page["notifications"]) == 2
    assert page["unread_count"] == 5
    assert page["notifications"][0]["title"] == "Event 4"

    # Unknown ID returns 404 on read
    assert (
        client.post("/api/notifications/does-not-exist/read").status_code
        == HTTPStatus.NOT_FOUND
    )

    # Marking already-read notification stays 200 and keeps unread_count accurate
    target = created_ids[0]
    assert client.post(f"/api/notifications/{target}/read").status_code == HTTPStatus.OK
    assert client.post(f"/api/notifications/{target}/read").status_code == HTTPStatus.OK
    assert client.get("/api/notifications").json()["unread_count"] == 4

    # read-all returns remaining updated count, then 0 on repeat
    assert client.post("/api/notifications/read-all").json()["updated"] == 4
    assert client.post("/api/notifications/read-all").json()["updated"] == 0

    # Clear all then clear again cleanly returns 0
    assert client.delete("/api/notifications").json()["deleted"] == 5
    assert client.delete("/api/notifications").json()["deleted"] == 0


def test_sse_pulse_emitted_only_when_notification_inserted(tmp_path: Path) -> None:
    """Publish SSE notification event on insert and skip when deduplicated."""
    db_path = tmp_path / "sse_pulse.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    broadcaster = LogEventBroadcaster()

    assert (
        push_notification(None, broadcaster, NotificationInput(title="X", message="Y"))
        is False
    )

    entry = NotificationInput(
        title="JobSpy Patch Available",
        message="v1.9.0",
        notif_type="sync",
        dedupe_key="jobspy-patch-1.9.0",
    )
    assert push_notification(repo, broadcaster, entry) is True
    assert push_notification(repo, broadcaster, entry) is False

    events = broadcaster.get_history(source="NOTIFICATION")
    assert len(events) == 1
    assert events[0].message == "JobSpy Patch Available"


def test_pypi_version_edge_cases_offline_and_upgrade_alerts(tmp_path: Path) -> None:
    """Compare numeric versions cleanly and emit alerts on patch upgrade routes."""
    assert is_newer_version("1.4.1", "1.10.0") is True
    assert is_newer_version("1.4.1", "v1.4.2") is True
    assert is_newer_version("1.4.1", "1.4.0") is False
    assert is_newer_version("not-installed", "1.9.0") is False
    assert is_newer_version("1.4.1", "invalid") is False

    offline_res = check_jobspy_update(
        version_provider=lambda: "1.4.1", pypi_fetcher=lambda: None
    )
    assert offline_res.checked is False and offline_res.update_available is False

    db_path = tmp_path / "patch_routes.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    app = create_app(repository=repo)
    app.state.jobspy_update_checker = lambda: JobSpyUpdateCheck(
        installed_version="1.4.1",
        latest_version=None,
        update_available=False,
        checked=False,
        message="Offline",
    )
    client = TestClient(app)
    offline_resp = client.post("/api/collect/sources/check-update").json()
    assert offline_resp["notified"] is False
    assert repo.list_notifications()[0] == []

    # Manual upgrade/verify notifications
    with patch(
        "jobhunt_api.api.routes.collection.JobSpyPatchManager.upgrade_and_verify",
        return_value=PatchUpgradeResult(
            status=PatchUpgradeStatus.PATCH_VERIFIED,
            previous_version="1.4.1",
            current_version="1.5.0",
            source=JobSourceName.LINKEDIN,
            quarantine_cleared=True,
            units_unquarantined=1,
            message="Verified LinkedIn after upgrading python-jobspy.",
        ),
    ):
        assert (
            client.post("/api/collect/sources/upgrade-and-verify").status_code
            == HTTPStatus.OK
        )

    with patch(
        "jobhunt_api.api.routes.collection.JobSpyPatchManager.upgrade_and_verify",
        return_value=PatchUpgradeResult(
            status=PatchUpgradeStatus.PATCH_PROBE_FAILED,
            previous_version="1.4.1",
            current_version="1.5.0",
            source=JobSourceName.NAUKRI,
            quarantine_cleared=False,
            units_unquarantined=0,
            message="Probe still failing for naukri.",
        ),
    ):
        assert (
            client.post("/api/collect/sources/naukri/upgrade-and-verify").status_code
            == HTTPStatus.OK
        )

    titles = [n.title for n in repo.list_notifications()[0]]
    assert "JobSpy Engine Verified" in titles
    assert "JobSpy Patch Warning" in titles


def test_orchestrator_bootstrap_partial_stopped_and_scheduler_alerts(
    tmp_path: Path,
) -> None:
    """Emit alerts for partial, stopped, precondition, and scheduler lifecycles."""
    # Case 1: Bootstrap blocked synchronously when no resume exists
    orch_no_res, repo_no_res, _, _ = _make_orchestrator(
        tmp_path / "no_res", with_resume=False
    )
    with pytest.raises(NoResumesConfiguredError):
        asyncio.run(orch_no_res.start_bootstrap_run(results_wanted=5))
    assert repo_no_res.list_notifications()[0] == []

    # Case 2: Resume removed mid-bootstrap -> Bootstrap Setup Incomplete
    orch_mid, repo_mid, _, resume_mgr_mid = _make_orchestrator(tmp_path / "mid_loss")

    async def _run_precondition_lost() -> None:
        await orch_mid.start_bootstrap_run(results_wanted=5)
        resume_mgr_mid.delete_resume(1)
        assert orch_mid._bootstrap_task is not None
        await orch_mid._bootstrap_task

    asyncio.run(_run_precondition_lost())
    mid_titles = [n.title for n in repo_mid.list_notifications()[0]]
    assert (
        "Bootstrap Setup Incomplete" in mid_titles
        or "Bootstrap Crawl Stopped" in mid_titles
    )

    # Case 3: Partial bootstrap (1 failing source leaves batch needing retry)
    orch_partial, repo_partial, _, _ = _make_orchestrator(
        tmp_path / "partial", failing_source=JobSourceName.NAUKRI
    )

    async def _run_partial() -> None:
        await orch_partial.start_bootstrap_run(results_wanted=5)
        assert orch_partial._bootstrap_task is not None
        await orch_partial._bootstrap_task

    asyncio.run(_run_partial())
    partial_notifs = repo_partial.list_notifications()[0]
    assert any(
        n.title == "Bootstrap Needs Retry" and n.type == "warning"
        for n in partial_notifs
    )

    # Case 4: Stopped bootstrap + Scheduler start & stop alerts
    orch_stop, repo_stop, _, _ = _make_orchestrator(tmp_path / "stop")

    async def _run_stop_and_scheduler() -> None:
        await orch_stop.start_bootstrap_run(results_wanted=5)
        await orch_stop.stop_scheduler()
        if orch_stop._bootstrap_task is not None:
            await orch_stop._bootstrap_task
        await orch_stop.start_scheduler()
        await orch_stop.stop_scheduler()

    asyncio.run(_run_stop_and_scheduler())
    stop_titles = [n.title for n in repo_stop.list_notifications()[0]]
    assert "Bootstrap Crawl Stopped" in stop_titles
    assert "Incremental Crawl Started" in stop_titles
    assert "Incremental Crawl Stopped" in stop_titles


def test_quarantine_dedupe_sweep_crash_and_slot_failure_alerts(
    tmp_path: Path,
) -> None:
    """Quarantine never spams on repeated sweeps and crashes emit error alerts."""
    orch, repo, state_store, resume_mgr = _make_orchestrator(
        tmp_path / "slot_err", failing_source=JobSourceName.NAUKRI
    )
    profiles = orch._profile_service.list_profiles(active_only=True)
    planned = CollectionPlanner(state_store).plan((to_search_profile(profiles[0]),))
    unit_id = planned.units[0].unit.unit_id
    state_store.save_state(
        SearchUnitState(unit_id=unit_id, source_failures={JobSourceName.NAUKRI: 2})
    )

    async def _run() -> None:
        await orch.run_collection(ignore_blackout=True, results_wanted=5)
        await orch.run_collection(ignore_blackout=True, results_wanted=5)

    asyncio.run(_run())
    quarantine_alerts = [
        n for n in repo.list_notifications()[0] if n.title == "Naukri Board Quarantined"
    ]
    assert len(quarantine_alerts) == 1

    # Slot unexpected runtime error and precondition halt
    async def _run_slot_failures() -> None:
        with patch.object(
            orch, "_run_collection_impl", side_effect=RuntimeError("Network reset")
        ):
            await orch._run_slot_pipeline("09:00")
        resume_mgr.delete_resume(1)
        await orch._run_slot_pipeline("12:00")

    asyncio.run(_run_slot_failures())
    titles = [n.title for n in repo.list_notifications()[0]]
    assert "Slot 09:00 Failed" in titles
    assert "Incremental Crawl Halted" in titles

    # Sweep unexpected exception (run_guarded_sweep error branch)
    orch_boom, repo_boom, _, _ = _make_orchestrator(
        tmp_path / "sweep_boom", exploding_source=JobSourceName.LINKEDIN
    )
    with (
        patch.object(
            repo_boom, "save_jobs", side_effect=RuntimeError("Disk I/O locked")
        ),
        pytest.raises(RuntimeError),
    ):
        asyncio.run(orch_boom.run_collection(ignore_blackout=True, results_wanted=5))
    assert any(
        n.title == "Collection Sweep Error" and n.type == "error"
        for n in repo_boom.list_notifications()[0]
    )
