"""Print every backend diagnostic log scenario offline using a temporary SQLite DB.

Example from the repository root:
    .venv/Scripts/python apps/api/scripts/diagnostic_logs_demo.py
"""

import asyncio
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from pydantic import HttpUrl

from jobhunt_api.api.app import create_app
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
)
from jobhunt_api.modules.collection.planning import InMemoryCollectionStateStore
from jobhunt_api.modules.collection.profiles.service import SearchProfileService
from jobhunt_api.modules.collection.runners import (
    EnricherPacing,
    JobDescriptionEnricher,
)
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


class _LinkedInPartialBoard(JobSource):
    def __init__(self, jobs: tuple[DiscoveredJobPosting, ...]) -> None:
        self._jobs = jobs

    @property
    def source_name(self) -> JobSourceName:
        return JobSourceName.LINKEDIN

    def collect_jobs(self, _search_request: JobSearchRequest) -> JobCollectionResult:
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


class _IndeedEmptyBoard(JobSource):
    @property
    def source_name(self) -> JobSourceName:
        return JobSourceName.INDEED

    def collect_jobs(self, _search_request: JobSearchRequest) -> JobCollectionResult:
        return JobCollectionResult(jobs=())


class _NaukriTimeoutBoard(JobSource):
    @property
    def source_name(self) -> JobSourceName:
        return JobSourceName.NAUKRI

    def collect_jobs(self, _search_request: JobSearchRequest) -> JobCollectionResult:
        def _boom() -> object:
            raise TimeoutError("secret-provider-session-cookie")

        return JobSpyCollectionRunner().run(
            source=JobSourceName.NAUKRI,
            collected_at=datetime.now(UTC),
            fetch_jobs=_boom,
        )


class _DemoDescriptionFetcher(JobDescriptionFetcher):
    def fetch_description(self, _source: JobSourceName, job_link: str) -> str | None:
        if job_link.endswith("/job-1"):
            return "Build distributed Python FastAPI services and PostgreSQL pipelines."
        if job_link.endswith("/job-2"):
            return None
        raise ValueError(
            "Timeout reading JD HTML\nTraceback details stripped to 1 line"
        )


def _sample_job(external_id: str, role: str, now: datetime) -> DiscoveredJobPosting:
    return DiscoveredJobPosting(
        job_id=build_job_identifier(JobSourceName.LINKEDIN, external_id),
        source=JobSourceName.LINKEDIN,
        role=role,
        company="DemoTech",
        location="Bengaluru",
        job_link=HttpUrl(f"https://example.com/linkedin/{external_id}"),
        description=None,
        collected_at=now,
    )


async def _run_demo() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db_path = root / "demo.db"
        init_database(db_path)
        repo = JobHuntRepository(db_path)
        broadcaster = LogEventBroadcaster()
        profiles = SearchProfileService(db_path=db_path)
        now = datetime(2026, 11, 26, 17, 0, tzinfo=UTC)  # Inside afternoon blackout

        def _resume_log(level: str, msg: str) -> None:
            repo.save_log(level=level, source="RESUME_MANAGER", message=msg)

        resumes = ResumeStorageManager(
            db_path, root / "resumes", log_emitter=_resume_log
        )
        settings_mgr = MatchingSettingsManager(root / "matching_settings.json")

        scraped_jobs = (
            _sample_job("job-1", "Senior Python Engineer", now),
            _sample_job("job-2", "Expired Role", now),
            _sample_job("job-3", "Broken JD Role", now),
        )
        enricher = JobDescriptionEnricher(
            repository=repo,
            fetcher=_DemoDescriptionFetcher(),
            pacing=EnricherPacing(jitter_fn=lambda: 0.0),
            broadcaster=broadcaster,
        )
        orchestrator = MasterCollectionOrchestrator(
            OrchestratorComponents(
                repository=repo,
                state_store=InMemoryCollectionStateStore(),
                profile_service=profiles,
                collectors=(
                    _LinkedInPartialBoard(scraped_jobs),
                    _IndeedEmptyBoard(),
                    _NaukriTimeoutBoard(),
                ),
                enricher=enricher,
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
            matching_settings_manager=settings_mgr,
            log_broadcaster=broadcaster,
        )
        client = TestClient(app, raise_server_exceptions=False)

        # 1. Pre-flight block & invalid resume upload rejection
        client.post("/api/collect/run?ignore_blackout=true")
        client.post(
            "/api/resumes/1/upload",
            data={"custom_name": "CV", "years_of_experience": "4.0"},
            files={"file": ("cv.pdf", b"%PDF-1.4", "application/pdf")},
        )
        resumes.save_resume(1, "Backend Resume", "# Python FastAPI SQLite", 4.5)
        profiles.create_profile(
            SearchProfile(
                name="Backend",
                keywords_list=(SearchKeywords(keywords="Python FastAPI"),),
                location="Bengaluru",
            )
        )

        # 2. Blackout window block, quarantine check, & full sweep
        client.post("/api/collect/run")
        client.post("/api/collect/sources/unknown/upgrade-and-verify")
        client.post("/api/collect/run?ignore_blackout=true&results_wanted=15")

        # 3. Scheduler slot bookends
        orchestrator._emit("INFO", "SCHEDULER", "Running slot slot_1400 (RUN_NOW).")
        await orchestrator.run_enrichment()
        orchestrator._emit("INFO", "SCHEDULER", "Slot slot_1400 finished.")
        client.post("/api/enrich/run")  # 0 pending manual click

        # 4. AI Matching missing key/test-connection & mock retry/approval
        client.post("/api/matching/test-connection", json={})
        client.post("/api/matching/run")
        settings_mgr.update_settings(
            MatchingSettingsUpdate(
                openrouter_api_key="sk-or-v1-demo-key-99999",
                selected_model="deepseek/deepseek-chat",
                match_threshold=70,
            )
        )
        valid_json = JobMatchEvaluationResult(
            evaluations=(
                ResumeEvaluation(
                    slot=1,
                    custom_name="Backend Resume",
                    years_of_experience=4.5,
                    score=92,
                    reasoning="Strong distributed Python backend match.",
                ),
            ),
            best_slot=1,
            best_resume_name="Backend Resume",
            highest_score=92,
            key_match_summary="Ideal Python FastAPI fit.",
        ).model_dump_json()

        attempts = {"count": 0}

        def _openrouter_handler(_request: httpx.Request) -> httpx.Response:
            attempts["count"] += 1
            if attempts["count"] == 1:
                return httpx.Response(503, json={"error": {"message": "Busy"}})
            return httpx.Response(
                200, json={"choices": [{"message": {"content": valid_json}}]}
            )

        app_engine = app.state.matching_batch_engine
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(_openrouter_handler)
        ) as http_client:
            with patch("asyncio.sleep", return_value=None):
                app_engine._evaluator = OpenRouterEvaluator(
                    api_key="sk-or-v1-demo-key-99999",
                    selected_model="deepseek/deepseek-chat",
                    client=http_client,
                    log_emitter=app_engine._log_emitter,
                )
                client.post("/api/matching/run")

        # 5. Storage clean compact, simulated purge OSError, & global API 500
        client.post("/api/hunt/maintenance/purge")
        with patch(
            "jobhunt_api.api.routes.hunt_logs.compact_and_purge_storage",
            side_effect=OSError("Permission denied on jobhunt.db"),
        ):
            client.post("/api/hunt/maintenance/purge")
        with patch.object(repo, "get_jobs", side_effect=RuntimeError("DB locked")):
            client.get("/api/jobs")

        rows = list(reversed(repo.get_recent_logs(limit=100)))
        print(f"\n=== DIAGNOSTIC LOGS DEMO ({len(rows)} lines) ===\n")
        for idx, row in enumerate(rows, start=1):
            ts = str(row["timestamp"])
            lvl = str(row["level"]).ljust(7)
            src = str(row["source"]).ljust(14)
            msg = str(row["message"])
            print(f"{idx:02d}. [{ts}] [{lvl}] [{src}] {msg}")
        print("\n=== END OF DEMO ===\n")


def main() -> None:
    """Execute the offline diagnostic logging demonstration."""
    asyncio.run(_run_demo())


if __name__ == "__main__":
    main()
