"""Detailed tests for diagnostic log payloads, edge cases, and non-duplication."""

from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import HttpUrl

from jobhunt_api.api.app import _normalize_log_level, create_app
from jobhunt_api.modules.collection.adapters.jobspy.common.collection_runner import (
    JobSpyCollectionRunner,
)
from jobhunt_api.modules.collection.contracts import (
    CollectionError,
    CollectionErrorCategory,
    CollectionWarning,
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
    OrchestratorRunStatus,
)
from jobhunt_api.modules.collection.planning import InMemoryCollectionStateStore
from jobhunt_api.modules.collection.profiles.service import SearchProfileService
from jobhunt_api.modules.collection.runners import (
    EnricherPacing,
    JobDescriptionEnricher,
)
from jobhunt_api.modules.collection.runners.runner import SourceSmokeRunner
from jobhunt_api.modules.collection.storage import JobHuntRepository, init_database
from jobhunt_api.modules.matching import (
    MatchingSettingsManager,
    MatchingSettingsUpdate,
)
from jobhunt_api.modules.matching.adapters.openrouter import OpenRouterEvaluator
from jobhunt_api.modules.matching.contracts import (
    JobMatchEvaluationResult,
    ResumeEvaluation,
)
from jobhunt_api.modules.resumes import ResumeStorageManager


class _PartialBoardCollector(JobSource):
    def __init__(self, jobs: tuple[DiscoveredJobPosting, ...]) -> None:
        self._jobs = jobs

    @property
    def source_name(self) -> JobSourceName:
        return JobSourceName.LINKEDIN

    def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
        return JobCollectionResult(
            jobs=self._jobs,
            errors=(
                CollectionError(
                    category=CollectionErrorCategory.RATE_LIMITED,
                    message="Page 2 throttled (HTTP 429)",
                    retryable=True,
                ),
            ),
            warnings=(CollectionWarning(message="Remote filter ignored by board"),),
        )


class _MultilineCrashingFetcher(JobDescriptionFetcher):
    def fetch_description(self, source: JobSourceName, job_link: str) -> str | None:
        raise ValueError("Line 1 failure\nLine 2 traceback detail")


def _sample_job(external_id: str, now: datetime) -> DiscoveredJobPosting:
    return DiscoveredJobPosting(
        job_id=build_job_identifier(JobSourceName.LINKEDIN, external_id),
        source=JobSourceName.LINKEDIN,
        role="Platform Engineer",
        company="DiagCorp",
        location="Bengaluru",
        job_link=HttpUrl(f"https://example.com/linkedin/{external_id}"),
        description=None,
        collected_at=now,
    )


def test_adapter_and_runner_preserve_exception_class_without_secret_leak() -> None:
    """Adapter and smoke runner preserve [ExceptionClass] while scrubbing payloads."""
    runner_adapter = JobSpyCollectionRunner()
    secret = "secret-bearer-token-xyz"

    def _boom() -> object:
        raise TimeoutError(secret)

    adapter_res = runner_adapter.run(
        source=JobSourceName.LINKEDIN,
        collected_at=datetime.now(UTC),
        fetch_jobs=_boom,
    )
    assert "[TimeoutError]" in adapter_res.errors[0].message
    assert secret not in adapter_res.errors[0].message

    class _CrashingSource(JobSource):
        @property
        def source_name(self) -> JobSourceName:
            return JobSourceName.INDEED

        def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
            raise KeyError(secret)

    smoke_report = SourceSmokeRunner(collectors=(_CrashingSource(),)).run(
        JobSearchRequest(
            role="Python", location="Bengaluru", hours_old=24, results_wanted=5
        )
    )
    msg = smoke_report.source_reports[0].errors[0].message
    assert "[KeyError]" in msg
    assert secret not in msg


def test_manual_preflight_blackout_and_partial_board_warnings_logged(
    tmp_path: Path,
) -> None:
    """Manual rejections and partial board errors/warnings write clear logs."""
    db_path = tmp_path / "diag_orchestrator.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    resumes = ResumeStorageManager(db_path, tmp_path / "resumes")
    profiles = SearchProfileService(db_path=db_path)
    broadcaster = LogEventBroadcaster()
    now = datetime(2026, 11, 26, 17, 0, tzinfo=UTC)  # Afternoon blackout

    job = _sample_job("p1", now)
    orchestrator = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=InMemoryCollectionStateStore(),
            profile_service=profiles,
            collectors=(_PartialBoardCollector((job,)),),
            broadcaster=broadcaster,
            clock=lambda: now,
            resume_manager=resumes,
        )
    )
    app = create_app(
        repository=repo,
        orchestrator=orchestrator,
        resume_manager=resumes,
        service=profiles,
        log_broadcaster=broadcaster,
    )
    client = TestClient(app)

    # 1. Missing resumes -> 400 + WARNING log
    res_no_resume = client.post("/api/collect/run?ignore_blackout=true")
    assert res_no_resume.status_code == HTTPStatus.BAD_REQUEST

    resumes.save_resume(1, "Backend Resume", "# Python FastAPI SQLite", 4.0)
    profiles.create_profile(
        SearchProfile(
            name="Platform",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
    )

    # 2. Afternoon blackout -> 403 + WARNING log
    res_blackout = client.post("/api/collect/run")
    assert res_blackout.status_code == HTTPStatus.FORBIDDEN

    # 3. Successful sweep with partial failure + warning
    res_ok = client.post("/api/collect/run?ignore_blackout=true&results_wanted=10")
    assert res_ok.status_code == HTTPStatus.OK

    logs = repo.get_recent_logs(limit=30)
    messages = [(row["level"], row["source"], str(row["message"])) for row in logs]

    assert any(
        lvl == "WARNING" and "Pre-flight check blocked sweep" in msg
        for lvl, _, msg in messages
    )
    assert any(
        lvl == "WARNING" and "blocked:" in msg.lower() for lvl, _, msg in messages
    )
    assert any(
        lvl == "INFO"
        and "1 role(s), 1 unit(s) (1 bootstrap, 0 incremental), target=10/board" in msg
        for lvl, _, msg in messages
    )
    assert any(
        lvl == "WARNING" and src == "LINKEDIN" and "Partial failure" in msg
        for lvl, src, msg in messages
    )
    assert any(
        lvl == "WARNING" and src == "LINKEDIN" and "Provider warning" in msg
        for lvl, src, msg in messages
    )


@pytest.mark.anyio
async def test_matching_warn_normalization_and_single_sqlite_write(
    tmp_path: Path,
) -> None:
    """OpenRouter retries emit WARNING and AI_MATCHER writes each log once."""
    assert _normalize_log_level("warn") == "WARNING"
    assert _normalize_log_level("unknown") == "INFO"

    db_path = tmp_path / "diag_matching.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    resumes = ResumeStorageManager(db_path, tmp_path / "resumes")
    resumes.save_resume(1, "Python Resume", "# Python FastAPI PostgreSQL", 5.0)

    settings_mgr = MatchingSettingsManager(tmp_path / "matching_settings.json")
    settings_mgr.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key="sk-or-v1-test-key-12345",
            selected_model="deepseek/deepseek-chat",
            match_threshold=70,
        )
    )

    ts = datetime.now(UTC)
    enriched_job = DiscoveredJobPosting(
        job_id=build_job_identifier(JobSourceName.LINKEDIN, "m1"),
        source=JobSourceName.LINKEDIN,
        role="Senior Python Engineer",
        company="MatchCorp",
        location="Bengaluru",
        job_link=HttpUrl("https://example.com/linkedin/m1"),
        description="Python FastAPI engineering role with distributed systems.",
        collected_at=ts,
    )
    repo.save_jobs([enriched_job])

    valid_json = JobMatchEvaluationResult(
        evaluations=(
            ResumeEvaluation(
                slot=1,
                custom_name="Python Resume",
                years_of_experience=5.0,
                score=91,
                reasoning="Strong match.",
            ),
        ),
        best_slot=1,
        best_resume_name="Python Resume",
        highest_score=91,
        key_match_summary="Excellent backend fit.",
    ).model_dump_json()

    attempts = {"count": 0}

    def _handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(503, json={"error": {"message": "Upstream busy"}})
        return httpx.Response(
            200, json={"choices": [{"message": {"content": valid_json}}]}
        )

    broadcaster = LogEventBroadcaster()
    app = create_app(
        repository=repo,
        resume_manager=resumes,
        matching_settings_manager=settings_mgr,
        log_broadcaster=broadcaster,
    )
    app_engine = app.state.matching_batch_engine

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        with patch("asyncio.sleep", return_value=None):
            app_engine._evaluator = OpenRouterEvaluator(
                api_key="sk-or-v1-test-key-12345",
                selected_model="deepseek/deepseek-chat",
                client=http_client,
                log_emitter=app_engine._log_emitter,
            )
            client = TestClient(app)
            resp = client.post("/api/matching/run")
            assert resp.status_code == HTTPStatus.OK

    logs = repo.get_recent_logs(limit=20)
    ai_logs = [row for row in logs if row["source"] == "AI_MATCHER"]
    messages = [str(row["message"]) for row in ai_logs]

    assert len(messages) == len(set(messages))
    warn_rows = [row for row in ai_logs if row["level"] == "WARNING"]
    assert len(warn_rows) == 1
    assert "attempt 1/3" in str(warn_rows[0]["message"])
    assert "[OpenRouterTransientError]" in str(warn_rows[0]["message"])
    assert any("model=deepseek/deepseek-chat" in msg for msg in messages)
    live_events = broadcaster.get_history(level="WARNING", source="AI_MATCHER")
    assert len(live_events) == 1


def test_enricher_multiline_crash_early_stop_and_purge_logs(tmp_path: Path) -> None:
    """Enricher collapses newlines/marks early stops; empty & failing purges log."""
    db_path = tmp_path / "diag_enrich_purge.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    first = _sample_job("e1", datetime.now(UTC))
    second = _sample_job("e2", datetime.now(UTC))
    repo.save_jobs([first, second])

    calls = {"n": 0}

    def _stop_after_one() -> bool:
        return calls["n"] >= 1

    class _CountingCrashFetcher(_MultilineCrashingFetcher):
        def fetch_description(self, source: JobSourceName, job_link: str) -> str | None:
            calls["n"] += 1
            return super().fetch_description(source, job_link)

    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=_CountingCrashFetcher(),
        pacing=EnricherPacing(jitter_fn=lambda: 0.0),
    )
    report = enricher.enrich_pending_jobs(should_stop=_stop_after_one)
    assert report.failed_count == 1

    logs = repo.get_recent_logs(limit=10)
    error_log = next(row for row in logs if row["level"] == "ERROR")
    assert "\n" not in str(error_log["message"])
    assert "[ValueError]: Line 1 failure Line 2 traceback detail" in str(
        error_log["message"]
    )
    summary_log = next(row for row in logs if row["level"] == "WARNING")
    assert "interrupted early" in str(summary_log["message"])

    # Mark remaining pending job unavailable so /api/enrich/run exercises 0-pending path
    for pending_row in repo.get_pending_description_jobs():
        repo.update_job_description(
            str(pending_row["job_id"]), None, status="UNAVAILABLE"
        )

    app = create_app(repository=repo)
    client = TestClient(app, raise_server_exceptions=False)
    assert client.post("/api/enrich/run").status_code == HTTPStatus.OK
    assert client.post("/api/hunt/maintenance/purge").status_code == HTTPStatus.OK

    with patch(
        "jobhunt_api.api.routes.hunt_logs.compact_and_purge_storage",
        side_effect=OSError("Disk full"),
    ):
        fail_res = client.post("/api/hunt/maintenance/purge")
        assert fail_res.status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    all_logs = repo.get_recent_logs(limit=20)
    assert any(
        row["source"] == "ENRICHER" and "0 pending jobs" in str(row["message"])
        for row in all_logs
    )
    assert any(
        row["source"] == "STORAGE" and "SQLite compacted cleanly" in str(row["message"])
        for row in all_logs
    )
    assert any(
        row["source"] == "STORAGE"
        and row["level"] == "ERROR"
        and "[OSError]: Disk full" in str(row["message"])
        for row in all_logs
    )


def test_global_api_500_handler_and_route_diagnostics_logged(
    tmp_path: Path,
) -> None:
    """Unhandled 500s, invalid uploads, patch rejections, and connection tests log."""
    db_path = tmp_path / "diag_global_routes.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    resumes = ResumeStorageManager(db_path, tmp_path / "resumes")
    profiles = SearchProfileService(db_path=db_path)
    settings_mgr = MatchingSettingsManager(tmp_path / "matching_settings.json")
    broadcaster = LogEventBroadcaster()

    app = create_app(
        repository=repo,
        resume_manager=resumes,
        service=profiles,
        matching_settings_manager=settings_mgr,
        log_broadcaster=broadcaster,
    )
    client = TestClient(app, raise_server_exceptions=False)

    # 1. Unhandled exception on /api/jobs hits global [API] handler
    with patch.object(repo, "get_jobs", side_effect=RuntimeError("SQLite corrupted")):
        res_500 = client.get("/api/jobs")
        assert res_500.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
        assert "[RuntimeError]: SQLite corrupted" in res_500.json()["detail"]

    # 2. Invalid resume file upload -> RESUME_MANAGER WARNING
    res_bad_md = client.post(
        "/api/resumes/1/upload",
        data={"custom_name": "CV", "years_of_experience": "3.0"},
        files={"file": ("resume.pdf", b"%PDF-1.4 binary", "application/pdf")},
    )
    assert res_bad_md.status_code == HTTPStatus.BAD_REQUEST

    # 3. Missing OpenRouter key connection test & settings update -> AI_MATCHER
    res_conn = client.post("/api/matching/test-connection", json={})
    assert res_conn.status_code == HTTPStatus.OK
    assert res_conn.json()["valid"] is False

    # 4. Unknown source patch verify -> COLLECTOR WARNING
    res_patch = client.post("/api/collect/sources/unknownboard/upgrade-and-verify")
    assert res_patch.status_code == HTTPStatus.BAD_REQUEST

    rows = repo.get_recent_logs(limit=20)
    assert any(
        r["source"] == "API"
        and r["level"] == "ERROR"
        and "GET /api/jobs" in str(r["message"])
        and "[RuntimeError]: SQLite corrupted" in str(r["message"])
        for r in rows
    )
    assert any(
        r["source"] == "RESUME_MANAGER"
        and r["level"] == "WARNING"
        and "Slot 1 upload rejected" in str(r["message"])
        for r in rows
    )
    assert any(
        r["source"] == "AI_MATCHER"
        and r["level"] == "WARNING"
        and "OpenRouter connection test" in str(r["message"])
        for r in rows
    )
    assert any(
        r["source"] == "COLLECTOR"
        and r["level"] == "WARNING"
        and "Patch verify rejected" in str(r["message"])
        for r in rows
    )


@pytest.mark.anyio
async def test_stop_event_mid_sweep_marks_outcome_cancelled_and_warning(
    tmp_path: Path,
) -> None:
    """Stopping mid-sweep logs a WARNING and returns OrchestratorRunStatus.CANCELLED."""
    db_path = tmp_path / "diag_stop.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    resumes = ResumeStorageManager(db_path, tmp_path / "resumes")
    resumes.save_resume(1, "Backend Resume", "# Python FastAPI", 4.0)
    profiles = SearchProfileService(db_path=db_path)
    profiles.create_profile(
        SearchProfile(
            name="Multi",
            keywords_list=(
                SearchKeywords(keywords="Python"),
                SearchKeywords(keywords="FastAPI"),
            ),
            location="Bengaluru",
        )
    )
    broadcaster = LogEventBroadcaster()
    now = datetime(2026, 11, 26, 14, 0, tzinfo=UTC)

    class _StoppingCollector(JobSource):
        def __init__(self) -> None:
            self.orchestrator: MasterCollectionOrchestrator | None = None

        @property
        def source_name(self) -> JobSourceName:
            return JobSourceName.LINKEDIN

        def collect_jobs(self, search_request: JobSearchRequest) -> JobCollectionResult:
            if self.orchestrator is not None:
                self.orchestrator._stop_event.set()
            return JobCollectionResult(jobs=(_sample_job("s1", now),))

    collector = _StoppingCollector()
    orchestrator = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=InMemoryCollectionStateStore(),
            profile_service=profiles,
            collectors=(collector,),
            broadcaster=broadcaster,
            clock=lambda: now,
            resume_manager=resumes,
        )
    )
    collector.orchestrator = orchestrator

    outcome = await orchestrator.run_collection(ignore_blackout=True)
    assert outcome.status == OrchestratorRunStatus.CANCELLED
    assert "halted early" in outcome.message
    assert "(1/2 units)" in outcome.message

    logs = repo.get_recent_logs(limit=15)
    assert any(
        r["source"] == "ORCHESTRATOR"
        and r["level"] == "WARNING"
        and "halted early" in str(r["message"])
        for r in logs
    )
