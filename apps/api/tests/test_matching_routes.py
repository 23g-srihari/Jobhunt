"""Tests for AI Job Matching settings, models, and batch endpoints."""

from collections.abc import Sequence
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import HttpUrl

import jobhunt_api.api.routes.matching as matching_mod
from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.contracts import (
    DiscoveredJobPosting,
    JobSourceName,
    build_job_identifier,
)
from jobhunt_api.modules.collection.storage import (
    JobHuntRepository,
    init_database,
)
from jobhunt_api.modules.matching import (
    InterviewRound,
    JobMatchEvaluationResult,
    JobMatchEvaluator,
    JobMatchingBatchEngine,
    JobMatchTarget,
    MatchingEngineConfig,
    MatchingSettingsManager,
    MatchingSettingsUpdate,
    ResumeEvaluation,
)
from jobhunt_api.modules.resumes import ResumeDetail, ResumeStorageManager


class DummyEvaluator(JobMatchEvaluator):
    """Stub evaluator returning static test evaluations."""

    def __init__(self, score: int = 85) -> None:
        self.score = score

    async def evaluate_job(
        self,
        target: JobMatchTarget,
        resumes: Sequence[ResumeDetail],
    ) -> JobMatchEvaluationResult:
        evals = tuple(
            ResumeEvaluation(
                slot=r.slot,
                custom_name=r.custom_name,
                years_of_experience=5.0,
                score=self.score,
                matching_skills=["Python", "FastAPI"],
                gap_skills=[],
                reasoning="Solid match for target requirements.",
            )
            for r in resumes
        )
        return JobMatchEvaluationResult(
            evaluations=evals,
            best_slot=resumes[0].slot,
            best_resume_name=resumes[0].custom_name,
            highest_score=self.score,
            experience_required_range="3-5 Years",
            key_match_summary="Strong match across skills and experience.",
            top_matching_skills=["Python", "FastAPI"],
            critical_gaps=[],
            salary_estimate="₹20L - ₹30L CTC",
            interview_prep_topics=["System Design", "Concurrency"],
            interview_rounds=[
                InterviewRound(
                    round_number=1,
                    round_name="Technical",
                    focus_areas="Data structures and Python internals",
                )
            ],
            referral_message=f"Hi, saw the open {target.role} role.",
        )


@pytest.fixture
def test_env(tmp_path: Path) -> dict[str, Any]:
    db_path = tmp_path / "test_jobhunt.db"
    init_database(db_path)
    repo = JobHuntRepository(db_path)
    resumes_dir = tmp_path / "resumes"
    resumes_dir.mkdir(parents=True, exist_ok=True)
    resume_mgr = ResumeStorageManager(db_path=db_path, storage_dir=resumes_dir)
    settings_path = tmp_path / "matching_settings.json"
    settings_mgr = MatchingSettingsManager(settings_path=settings_path)
    evaluator = DummyEvaluator(score=85)
    engine = JobMatchingBatchEngine(
        repository=repo,
        resume_manager=resume_mgr,
        evaluator=evaluator,
        config=MatchingEngineConfig(settings_manager=settings_mgr),
    )
    app = create_app(
        repository=repo,
        resume_manager=resume_mgr,
        matching_settings_manager=settings_mgr,
        matching_batch_engine=engine,
    )
    client = TestClient(app)
    return {
        "client": client,
        "repo": repo,
        "resume_mgr": resume_mgr,
        "settings_mgr": settings_mgr,
        "engine": engine,
        "evaluator": evaluator,
    }


def _seed_job(repo: JobHuntRepository, raw_id: str, desc: str) -> str:
    url = f"https://example.com/job/{raw_id}"
    jid = build_job_identifier(JobSourceName.LINKEDIN, url)
    job = DiscoveredJobPosting(
        job_id=jid,
        source=JobSourceName.LINKEDIN,
        role="Backend Engineer",
        company="TechCorp",
        location="Bengaluru, India",
        job_link=HttpUrl(url),
        description=desc,
        collected_at=datetime.now(UTC),
    )
    repo.save_jobs([job])
    return jid


def test_get_matching_settings(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    resp = client.get("/api/matching/settings")
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert data["concurrency"] == 5
    assert data["match_threshold"] == 70
    assert data["has_api_key"] is False


def test_update_matching_settings(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    resp = client.post(
        "/api/matching/settings",
        json={
            "openrouter_api_key": "sk-or-v1-abcdef1234567890abcdef1234567890",
            "selected_model": "deepseek/deepseek-chat",
            "concurrency": 50,
            "match_threshold": 75,
        },
    )
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert data["concurrency"] == 50
    assert data["match_threshold"] == 75
    assert data["has_api_key"] is True
    assert data["masked_api_key"].startswith("sk-or-v1-")


def test_update_settings_concurrency_boundaries(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    r_high = client.post("/api/matching/settings", json={"concurrency": 51})
    assert r_high.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

    r_low = client.post("/api/matching/settings", json={"concurrency": 0})
    assert r_low.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_update_settings_conflict_when_running(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    engine: JobMatchingBatchEngine = test_env["engine"]
    engine._is_running = True
    try:
        resp = client.post(
            "/api/matching/settings",
            json={"concurrency": 2},
        )
        assert resp.status_code == HTTPStatus.CONFLICT
    finally:
        engine._is_running = False


def test_update_settings_preserves_and_clears_key(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    client.post(
        "/api/matching/settings",
        json={"openrouter_api_key": "sk-or-v1-supersecret123456"},
    )
    resp1 = client.post("/api/matching/settings", json={"concurrency": 4})
    assert resp1.json()["has_api_key"] is True
    resp2 = client.post("/api/matching/settings", json={"clear_api_key": True})
    assert resp2.json()["has_api_key"] is False


def test_test_connection_no_key(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    resp = client.post("/api/matching/test-connection", json={})
    assert resp.status_code == HTTPStatus.OK
    assert resp.json()["valid"] is False
    assert "No OpenRouter API key" in resp.json()["message"]


def test_test_connection_mocked(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    with patch(
        "jobhunt_api.modules.matching.adapters.openrouter.OpenRouterEvaluator.test_connection",
        new_callable=AsyncMock,
        return_value=(True, "Connected to OpenRouter"),
    ):
        resp = client.post(
            "/api/matching/test-connection",
            json={"api_key": "sk-or-v1-test-key"},
        )
        assert resp.status_code == HTTPStatus.OK
        assert resp.json()["valid"] is True


def test_list_models_dynamic_filtering(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    fake_data = [
        {
            "id": "meta-llama/llama-3.3-70b-instruct:free",
            "name": "Llama 3.3 Free",
            "context_length": 131072,
            "architecture": {"modality": "text->text"},
            "pricing": {"prompt": "0.0", "completion": "0.0"},
        },
        {
            "id": "black-forest-labs/flux-1-schnell",
            "name": "Flux Schnell",
            "context_length": 0,
            "architecture": {"modality": "text->image"},
            "pricing": {"prompt": "0.003", "completion": "0.0"},
        },
    ]
    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_resp = AsyncMock()
        mock_resp.status_code = 200
        mock_resp.json = lambda: {"data": fake_data}
        mock_get.return_value = mock_resp

        resp = client.get("/api/matching/models?refresh=true")
        assert resp.status_code == HTTPStatus.OK
        models = resp.json()
        assert len(models) == 1
        assert models[0]["id"] == "meta-llama/llama-3.3-70b-instruct:free"
        assert models[0]["is_free"] is True


def test_list_models_offline_empty(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    matching_mod._cached_models = (0.0, [])
    with patch("httpx.AsyncClient.get", side_effect=Exception("Network error")):
        resp = client.get("/api/matching/models?refresh=true")
        assert resp.status_code == HTTPStatus.OK
        assert resp.json() == []


def test_status_guard_states(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    resume_mgr: ResumeStorageManager = test_env["resume_mgr"]
    settings_mgr: MatchingSettingsManager = test_env["settings_mgr"]
    repo: JobHuntRepository = test_env["repo"]

    r1 = client.get("/api/matching/status").json()
    assert r1["can_run"] is False
    assert len(r1["missing_requirements"]) == 3

    key_update = MatchingSettingsUpdate(openrouter_api_key="sk-or-v1-validkey1234")
    settings_mgr.update_settings(key_update)
    resume_mgr.save_resume(1, "Senior Backend", "# Resume\n" + "x" * 200)

    r2 = client.get("/api/matching/status").json()
    assert r2["can_run"] is False

    _seed_job(repo, "job:101", "A" * 60)
    r3 = client.get("/api/matching/status").json()
    assert r3["can_run"] is True
    assert r3["pending_jobs_count"] == 1
    assert r3["missing_requirements"] == []


def test_run_batch_validations_and_draining(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    resume_mgr: ResumeStorageManager = test_env["resume_mgr"]
    settings_mgr: MatchingSettingsManager = test_env["settings_mgr"]
    repo: JobHuntRepository = test_env["repo"]

    assert client.post("/api/matching/run").status_code == HTTPStatus.BAD_REQUEST

    resume_mgr.save_resume(1, "Senior Backend", "# Resume\n" + "x" * 200)
    assert client.post("/api/matching/run").status_code == HTTPStatus.BAD_REQUEST

    key_update = MatchingSettingsUpdate(openrouter_api_key="sk-or-v1-validkey1234")
    settings_mgr.update_settings(key_update)
    _seed_job(repo, "job:201", "B" * 60)
    _seed_job(repo, "job:202", "C" * 60)

    resp = client.post("/api/matching/run")
    assert resp.status_code == HTTPStatus.OK
    data = resp.json()
    assert data["status"] == "COMPLETED"
    assert data["total_processed"] == 2
    assert data["approved_count"] == 2
    assert len(repo.get_pending_ai_jobs()) == 0


def test_run_batch_conflict_when_running(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    engine: JobMatchingBatchEngine = test_env["engine"]
    engine._is_running = True
    try:
        resp = client.post("/api/matching/run")
        assert resp.status_code == HTTPStatus.CONFLICT
    finally:
        engine._is_running = False


def test_stop_matching_batch(test_env: dict[str, Any]) -> None:
    client: TestClient = test_env["client"]
    resp = client.post("/api/matching/stop")
    assert resp.status_code == HTTPStatus.OK
    assert resp.json()["status"] == "STOPPING"
