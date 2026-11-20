"""Exhaustive tests for the AI Job Matching Batch Engine."""

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import HttpUrl

from jobhunt_api.modules.collection.contracts import (
    DiscoveredJobPosting,
    JobSourceName,
    build_job_identifier,
)
from jobhunt_api.modules.collection.storage import (
    JobHuntRepository,
    get_connection,
    init_database,
)
from jobhunt_api.modules.matching import (
    InterviewRound,
    JobMatchEvaluationResult,
    JobMatchEvaluator,
    JobMatchingBatchEngine,
    JobMatchTarget,
    MatchingEngineConfig,
    ResumeEvaluation,
)
from jobhunt_api.modules.resumes import ResumeDetail, ResumeStorageManager


class MockEvaluator(JobMatchEvaluator):
    """Predictable evaluator for testing batch engine and concurrency."""

    def __init__(self, score_mapping: dict[str, int] | None = None) -> None:
        self.score_mapping = score_mapping or {}
        self.evaluated_jobs: list[str] = []
        self.concurrent_count = 0
        self.max_observed_concurrency = 0

    async def evaluate_job(
        self,
        target: JobMatchTarget,
        resumes: Sequence[ResumeDetail],
    ) -> JobMatchEvaluationResult:
        assert all(r.years_of_experience >= 0.0 for r in resumes)
        self.concurrent_count += 1
        self.max_observed_concurrency = max(
            self.max_observed_concurrency, self.concurrent_count
        )
        await asyncio.sleep(0.02)
        self.concurrent_count -= 1

        self.evaluated_jobs.append(target.job_id)
        score = self.score_mapping.get(target.job_id, 75)

        evals = tuple(
            ResumeEvaluation(
                slot=r.slot,
                custom_name=r.custom_name,
                years_of_experience=r.years_of_experience,
                score=score if r.slot == 1 else max(0, score - 20),
                reasoning=f"Matched for {r.custom_name}",
            )
            for r in resumes
        )

        best_resume = resumes[0]
        return JobMatchEvaluationResult(
            evaluations=evals,
            best_slot=best_resume.slot,
            best_resume_name=best_resume.custom_name,
            highest_score=score,
            experience_required_range="3 - 5 Years",
            key_match_summary=f"Evaluation summary with score {score}%",
            top_matching_skills=["Python", "FastAPI"],
            critical_gaps=["Kubernetes"],
            salary_estimate="₹25L - ₹35L CTC",
            interview_prep_topics=["System Design", "Asyncio"],
            interview_rounds=[
                InterviewRound(
                    round_number=1,
                    round_name="Screen",
                    focus_areas="Background and experience",
                )
            ],
            referral_message="Hi [Name], reaching out regarding the role...",
        )


def _seed_test_jobs(repo: JobHuntRepository, count: int = 10) -> list[str]:
    jobs = []
    for i in range(count):
        url = f"https://www.linkedin.com/jobs/view/batch-test-{i}"
        job_id = build_job_identifier(JobSourceName.LINKEDIN, url)
        jobs.append(
            DiscoveredJobPosting(
                job_id=job_id,
                source=JobSourceName.LINKEDIN,
                role=f"Role #{i}",
                company="Test Corp",
                location="Bengaluru",
                job_link=HttpUrl(url),
                description=(f"Senior Python Engineer with 8+ years experience #{i}."),
                collected_at=datetime.now(UTC),
            )
        )
    repo.save_jobs(jobs)
    return [j.job_id for j in jobs]


@pytest.fixture
def test_setup(
    tmp_path: Path,
) -> tuple[JobHuntRepository, ResumeStorageManager]:
    db_file = tmp_path / "jobhunt.db"
    resumes_dir = tmp_path / "resumes"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_file, resumes_dir)

    resume_mgr.save_resume(
        1, "Senior Java Fullstack", "# Skills: Java, Spring Boot", 7.0
    )
    resume_mgr.save_resume(2, "AI Engineer", "# Skills: Python, PyTorch", 3.0)

    return repo, resume_mgr


@pytest.mark.anyio
async def test_batch_engine_concurrency_and_threshold(
    test_setup: tuple[JobHuntRepository, ResumeStorageManager],
) -> None:
    """Batch engine dispatches with semaphore and splits approved vs rejected."""
    repo, resume_mgr = test_setup
    job_ids = _seed_test_jobs(repo, count=6)

    score_mapping = {
        job_ids[0]: 85,
        job_ids[1]: 92,
        job_ids[2]: 70,
        job_ids[3]: 69,
        job_ids[4]: 40,
        job_ids[5]: 78,
    }
    evaluator = MockEvaluator(score_mapping)
    config = MatchingEngineConfig(concurrency=3, match_threshold=70)
    engine = JobMatchingBatchEngine(
        repository=repo,
        resume_manager=resume_mgr,
        evaluator=evaluator,
        config=config,
    )

    report = await engine.run_batch(limit=10)

    assert report.total_processed == 6
    assert report.approved_count == 4
    assert report.rejected_count == 2
    assert report.failed_count == 0
    assert evaluator.max_observed_concurrency <= 3

    approved = repo.get_approved_jobs()
    assert len(approved) == 4
    assert approved[0]["match_score"] == 92
    assert approved[0]["salary_estimate"] == "₹25L - ₹35L CTC"
    assert approved[0]["experience_required_range"] == "3 - 5 Years"
    assert "reaching out" in str(approved[0]["referral_message"])
    assert approved[1]["match_score"] == 85
    assert approved[2]["match_score"] == 78
    assert approved[3]["match_score"] == 70


@pytest.mark.anyio
async def test_batch_engine_skips_when_zero_resumes(tmp_path: Path) -> None:
    """When no resumes exist, batch engine cleanly returns without calling evaluator."""
    db_file = tmp_path / "jobhunt.db"
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_file, tmp_path / "resumes")
    _seed_test_jobs(repo, count=3)

    evaluator = MockEvaluator()
    engine = JobMatchingBatchEngine(repo, resume_mgr, evaluator)

    report = await engine.run_batch()
    assert report.total_processed == 0
    assert len(evaluator.evaluated_jobs) == 0


@pytest.mark.anyio
async def test_batch_engine_error_handling_marks_failed(
    test_setup: tuple[JobHuntRepository, ResumeStorageManager],
) -> None:
    """When evaluator raises exception, job is marked FAILED without crashing batch."""
    repo, resume_mgr = test_setup
    _seed_test_jobs(repo, count=2)

    class FlakyEvaluator(JobMatchEvaluator):
        async def evaluate_job(
            self,
            target: JobMatchTarget,
            resumes: Sequence[ResumeDetail],
        ) -> JobMatchEvaluationResult:
            raise ConnectionError("Simulated OpenRouter network blip")

    engine = JobMatchingBatchEngine(repo, resume_mgr, FlakyEvaluator())
    report = await engine.run_batch()

    assert report.total_processed == 2
    assert report.failed_count == 2
    assert report.approved_count == 0

    with get_connection(repo.db_path) as conn:
        statuses = [
            r["ai_status"]
            for r in conn.execute("SELECT ai_status FROM raw_job_hunt").fetchall()
        ]
        assert all(s == "FAILED" for s in statuses)


@pytest.mark.anyio
async def test_batch_engine_drain_graceful_stop(
    test_setup: tuple[JobHuntRepository, ResumeStorageManager],
) -> None:
    """Calling request_stop midway prevents new jobs from dispatching."""
    repo, resume_mgr = test_setup
    _seed_test_jobs(repo, count=10)

    class SlowEvaluator(JobMatchEvaluator):
        async def evaluate_job(
            self,
            target: JobMatchTarget,
            resumes: Sequence[ResumeDetail],
        ) -> JobMatchEvaluationResult:
            await asyncio.sleep(0.05)
            best_resume = resumes[0]
            return JobMatchEvaluationResult(
                evaluations=tuple(
                    ResumeEvaluation(
                        slot=r.slot,
                        custom_name=r.custom_name,
                        years_of_experience=r.years_of_experience,
                        score=80,
                        reasoning="Fit",
                    )
                    for r in resumes
                ),
                best_slot=best_resume.slot,
                best_resume_name=best_resume.custom_name,
                highest_score=80,
                key_match_summary="Fit",
            )

    config = MatchingEngineConfig(concurrency=2)
    engine = JobMatchingBatchEngine(
        repo,
        resume_mgr,
        SlowEvaluator(),
        config=config,
    )

    async def _stop_soon() -> None:
        await asyncio.sleep(0.02)
        engine.request_stop()

    report, _ = await asyncio.gather(engine.run_batch(limit=10), _stop_soon())
    assert report.approved_count < 10
