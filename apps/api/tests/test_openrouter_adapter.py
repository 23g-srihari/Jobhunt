"""Exhaustive unit tests for OpenRouter client adapter and circuit breaker."""

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from pydantic import HttpUrl

from jobhunt_api.modules.collection.contracts import (
    DiscoveredJobPosting,
    JobSourceName,
)
from jobhunt_api.modules.collection.storage import JobHuntRepository
from jobhunt_api.modules.matching.adapters.openrouter import (
    OpenRouterAuthenticationError,
    OpenRouterConfigurationError,
    OpenRouterCreditExhaustedError,
    OpenRouterDailyLimitError,
    OpenRouterEvaluator,
    OpenRouterModelUnavailableError,
)
from jobhunt_api.modules.matching.contracts import (
    ExperienceVerdict,
    JobMatchEvaluationResult,
    JobMatchTarget,
    MatchingEngineConfig,
    ResumeEvaluation,
)
from jobhunt_api.modules.matching.evaluator import EvaluationFatalError
from jobhunt_api.modules.matching.service import JobMatchingBatchEngine
from jobhunt_api.modules.resumes import ResumeDetail, ResumeStorageManager


def _sample_target() -> JobMatchTarget:
    return JobMatchTarget(
        job_id="test:1",
        role="Senior Python Engineer",
        company="Acme Corp",
        location="Bengaluru",
        description="Looking for Python, FastAPI, and PostgreSQL engineer.",
    )


def _sample_resume() -> ResumeDetail:
    return ResumeDetail(
        slot=1,
        custom_name="Python Backend",
        years_of_experience=3.5,
        file_name="resume_1.md",
        raw_markdown="# Summary\nPython FastAPI PostgreSQL engineer.",
        char_count=50,
        created_at="2026-11-20T00:00:00Z",
        updated_at="2026-11-20T00:00:00Z",
    )


def _sample_valid_eval_json() -> str:
    res = JobMatchEvaluationResult(
        evaluations=(
            ResumeEvaluation(
                slot=1,
                custom_name="Python Backend",
                years_of_experience=3.5,
                score=88,
                experience_verdict=ExperienceVerdict.MEETS,
                matching_skills=["Python", "FastAPI"],
                gap_skills=[],
                reasoning="Great match on all parameters.",
            ),
        ),
        best_slot=1,
        best_resume_name="Python Backend",
        highest_score=88,
        experience_required_range="3 - 5 Years",
        key_match_summary="Strong direct fit.",
        top_matching_skills=["Python", "FastAPI"],
        critical_gaps=[],
        salary_estimate="₹ 25 - 35 LPA",
        interview_prep_topics=["FastAPI concurrency"],
        interview_rounds=[],
        referral_message="Hi team, reaching out regarding the role.",
    )
    return res.model_dump_json()


@pytest.mark.anyio
async def test_missing_api_key_raises_configuration_error() -> None:
    evaluator = OpenRouterEvaluator(api_key="")
    with pytest.raises(OpenRouterConfigurationError, match="not configured"):
        await evaluator.evaluate_job(_sample_target(), [_sample_resume()])
    await evaluator.close()


@pytest.mark.anyio
async def test_successful_job_evaluation() -> None:
    mock_payload = {
        "choices": [
            {
                "message": {
                    "content": f"```json\n{_sample_valid_eval_json()}\n```"
                }
            }
        ]
    }

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=mock_payload)

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-v1-valid-test-key", client=client
        )
        result = await evaluator.evaluate_job(
            _sample_target(), [_sample_resume()]
        )
        assert result.highest_score == 88
        assert result.best_resume_name == "Python Backend"


@pytest.mark.anyio
async def test_model_unavailable_on_404_raises_fatal_error() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404, json={"error": {"message": "Model 'xyz' not found on OpenRouter"}}
        )

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-v1-test-key",
            selected_model="non-existent/model",
            client=client,
        )
        with pytest.raises(OpenRouterModelUnavailableError) as exc_info:
            await evaluator.evaluate_job(_sample_target(), [_sample_resume()])
        assert isinstance(exc_info.value, EvaluationFatalError)
        assert "not found or removed" in str(exc_info.value)


@pytest.mark.anyio
async def test_retries_exhausted_raises_model_unavailable() -> None:
    call_counts = {"attempts": 0}

    def _handler(request: httpx.Request) -> httpx.Response:
        call_counts["attempts"] += 1
        return httpx.Response(500, json={"error": {"message": "Server error"}})

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-v1-test-key", client=client
        )
        with pytest.raises(
            OpenRouterModelUnavailableError, match="failed after 3 attempts"
        ):
            await evaluator.evaluate_job(_sample_target(), [_sample_resume()])
        assert call_counts["attempts"] == 3


def test_retry_after_header_calculation() -> None:
    evaluator = OpenRouterEvaluator(api_key="dummy")
    response_with_header = httpx.Response(
        429, headers={"Retry-After": "8.5"}
    )
    sleep_val = evaluator._calculate_backoff_sleep(response_with_header, 1)
    assert sleep_val == 8.5

    # Cap test at 30s
    response_large = httpx.Response(429, headers={"Retry-After": "120"})
    assert evaluator._calculate_backoff_sleep(response_large, 1) == 30.0


@pytest.mark.anyio
async def test_authentication_error_on_401_or_403() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "Unauthorized"}})

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-v1-revoked-key", client=client
        )
        with pytest.raises(OpenRouterAuthenticationError) as exc_info:
            await evaluator.evaluate_job(_sample_target(), [_sample_resume()])
        assert isinstance(exc_info.value, EvaluationFatalError)


@pytest.mark.anyio
async def test_credit_exhausted_on_402() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            402, json={"error": {"message": "Insufficient credits"}}
        )

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-v1-test-key", client=client
        )
        with pytest.raises(OpenRouterCreditExhaustedError) as exc_info:
            await evaluator.evaluate_job(_sample_target(), [_sample_resume()])
        assert isinstance(exc_info.value, EvaluationFatalError)


@pytest.mark.anyio
async def test_daily_limit_on_429() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429, json={"error": {"message": "Daily limit reached for free model"}}
        )

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        evaluator = OpenRouterEvaluator(
            api_key="sk-or-v1-test-key", client=client
        )
        with pytest.raises(OpenRouterDailyLimitError) as exc_info:
            await evaluator.evaluate_job(_sample_target(), [_sample_resume()])
        assert isinstance(exc_info.value, EvaluationFatalError)


@pytest.mark.anyio
async def test_test_connection_endpoint() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if "Bearer valid" in request.headers.get("Authorization", ""):
            return httpx.Response(
                200,
                json={"data": {"label": "Production Key", "limit": 100.0}},
            )
        return httpx.Response(401, json={"error": {"message": "Bad Key"}})

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        evaluator = OpenRouterEvaluator(api_key="valid", client=client)
        success, msg = await evaluator.test_connection()
        assert success is True
        assert "Production Key" in msg

        bad_success, bad_msg = await evaluator.test_connection("invalid")
        assert bad_success is False
        assert "401" in bad_msg


@pytest.mark.anyio
async def test_circuit_breaker_halts_batch_engine(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    resumes_dir = tmp_path / "resumes"
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_path=db_file, storage_dir=resumes_dir)
    resume_mgr.save_resume(1, "Backend", "# Experience", 3.0)

    # Insert 5 raw jobs with description >= 50 chars so get_pending_ai_jobs selects them
    jobs = [
        DiscoveredJobPosting(
            job_id=f"job:{i}",
            source=JobSourceName.LINKEDIN,
            role=f"Role {i}",
            company="Company",
            location="Bengaluru",
            job_link=HttpUrl(f"https://www.linkedin.com/jobs/view/{i}"),
            description=(
                "Senior Python Engineer with 5+ years experience building "
                "distributed backend microservices and REST APIs."
            ),
            collected_at=datetime.now(UTC),
        )
        for i in range(5)
    ]
    repo.save_jobs(jobs)

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"error": {"message": "Out of credits"}})

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        evaluator = OpenRouterEvaluator(api_key="test-key", client=client)
        engine = JobMatchingBatchEngine(
            repository=repo,
            resume_manager=resume_mgr,
            evaluator=evaluator,
            config=MatchingEngineConfig(concurrency=2),
        )

        report = await engine.run_batch()
        assert engine.is_running is False
        assert report.approved_count == 0
        # Engine stopped immediately upon tripping circuit breaker
        assert engine._stop_requested is True
