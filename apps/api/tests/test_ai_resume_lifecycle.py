"""Exhaustive tests for resume mutation lifecycle (update/delete/add) in AI matching."""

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
    init_database,
)
from jobhunt_api.modules.matching import (
    JobMatchEvaluationResult,
    JobMatchEvaluator,
    JobMatchingBatchEngine,
    JobMatchTarget,
    MatchingEngineConfig,
    ResumeEvaluation,
)
from jobhunt_api.modules.resumes import ResumeDetail, ResumeStorageManager


class LifecycleRecordingEvaluator(JobMatchEvaluator):
    """Evaluator that records which resume slots were supplied for each job."""

    def __init__(self) -> None:
        self.received_resumes: dict[str, list[ResumeDetail]] = {}

    async def evaluate_job(
        self,
        target: JobMatchTarget,
        resumes: Sequence[ResumeDetail],
    ) -> JobMatchEvaluationResult:
        self.received_resumes[target.job_id] = list(resumes)
        best = resumes[0]
        evals = tuple(
            ResumeEvaluation(
                slot=r.slot,
                custom_name=r.custom_name,
                years_of_experience=r.years_of_experience,
                score=85 if r.slot == best.slot else 50,
                reasoning=f"Matched {r.custom_name} with {r.years_of_experience} yrs",
            )
            for r in resumes
        )
        return JobMatchEvaluationResult(
            evaluations=evals,
            best_slot=best.slot,
            best_resume_name=best.custom_name,
            highest_score=85,
            key_match_summary="Approved candidate match",
        )


def _seed_one_job(repo: JobHuntRepository, index: int) -> str:
    url = f"https://www.linkedin.com/jobs/view/lifecycle-test-{index}"
    job_id = build_job_identifier(JobSourceName.LINKEDIN, url)
    repo.save_jobs(
        [
            DiscoveredJobPosting(
                job_id=job_id,
                source=JobSourceName.LINKEDIN,
                role=f"Backend Lead #{index}",
                company="Lifecycle Inc",
                location="Bengaluru",
                job_link=HttpUrl(url),
                description=(
                    f"Senior Python Engineer with 8+ years experience #{index}."
                ),
                collected_at=datetime.now(UTC),
            )
        ]
    )
    return job_id


@pytest.fixture
def lifecycle_setup(
    tmp_path: Path,
) -> tuple[JobHuntRepository, ResumeStorageManager]:
    db_file = tmp_path / "jobhunt.db"
    resumes_dir = tmp_path / "resumes"
    init_database(db_file)
    repo = JobHuntRepository(db_file)
    resume_mgr = ResumeStorageManager(db_file, resumes_dir)
    return repo, resume_mgr


@pytest.mark.anyio
async def test_resume_update_leaves_previously_approved_jobs_untouched(
    lifecycle_setup: tuple[JobHuntRepository, ResumeStorageManager],
) -> None:
    """Updating a resume's markdown or name only affects future jobs."""
    repo, resume_mgr = lifecycle_setup
    resume_mgr.save_resume(1, "Initial V1 Profile", "# Java 11 developer", 3.0)

    job1_id = _seed_one_job(repo, index=1)
    evaluator = LifecycleRecordingEvaluator()
    engine = JobMatchingBatchEngine(repo, resume_mgr, evaluator)

    # 1. Process job 1
    report1 = await engine.run_batch()
    assert report1.approved_count == 1

    approved = repo.get_approved_jobs()
    assert len(approved) == 1
    assert approved[0]["matched_resume_name"] == "Initial V1 Profile"
    assert approved[0]["match_score"] == 85

    # 2. Update Resume 1 to V2
    resume_mgr.save_resume(1, "Upgraded V2 Profile", "# Java 21 + Spring Boot 3", 5.0)

    # 3. Process new job 2
    job2_id = _seed_one_job(repo, index=2)
    report2 = await engine.run_batch()
    assert report2.approved_count == 1

    # 4. Verify historical job 1 was NOT modified, and job 2 used V2
    all_approved = repo.get_approved_jobs()
    assert len(all_approved) == 2
    job1_record = next(j for j in all_approved if j["job_id"] == job1_id)
    job2_record = next(j for j in all_approved if j["job_id"] == job2_id)

    assert job1_record["matched_resume_name"] == "Initial V1 Profile"
    assert job2_record["matched_resume_name"] == "Upgraded V2 Profile"


@pytest.mark.anyio
async def test_resume_deletion_preserves_historical_evaluations(
    lifecycle_setup: tuple[JobHuntRepository, ResumeStorageManager],
) -> None:
    """Deleting a resume preserves historical approved jobs and adjusts future jobs."""
    repo, resume_mgr = lifecycle_setup
    resume_mgr.save_resume(1, "Profile One", "# Backend skills", 6.0)
    resume_mgr.save_resume(2, "Profile Two", "# AI skills", 2.0)

    job1_id = _seed_one_job(repo, index=1)
    evaluator = LifecycleRecordingEvaluator()
    engine = JobMatchingBatchEngine(repo, resume_mgr, evaluator)

    await engine.run_batch()
    assert len(repo.get_approved_jobs()) == 1

    # Delete resume slot 2
    deleted = resume_mgr.delete_resume(2)
    assert deleted is True

    # Historical approved jobs remain preserved
    approved_after_delete = repo.get_approved_jobs()
    assert len(approved_after_delete) == 1
    assert approved_after_delete[0]["job_id"] == job1_id

    # Add job 2 and evaluate
    job2_id = _seed_one_job(repo, index=2)
    await engine.run_batch()

    # Evaluator only received slot 1 for job 2
    supplied_resumes = evaluator.received_resumes[job2_id]
    assert len(supplied_resumes) == 1
    assert supplied_resumes[0].slot == 1
    assert supplied_resumes[0].years_of_experience == 6.0


@pytest.mark.anyio
async def test_adding_new_resume_only_evaluates_new_pending_jobs(
    lifecycle_setup: tuple[JobHuntRepository, ResumeStorageManager],
) -> None:
    """A new resume slot is only used for future un-evaluated jobs."""
    repo, resume_mgr = lifecycle_setup
    resume_mgr.save_resume(1, "Base Profile", "# Core experience", 2.0)

    class LowScoreEvaluator(JobMatchEvaluator):
        async def evaluate_job(
            self, target: JobMatchTarget, resumes: Sequence[ResumeDetail]
        ) -> JobMatchEvaluationResult:
            return JobMatchEvaluationResult(
                evaluations=tuple(
                    ResumeEvaluation(
                        slot=r.slot,
                        custom_name=r.custom_name,
                        years_of_experience=r.years_of_experience,
                        score=55,
                        reasoning="Under qualified",
                    )
                    for r in resumes
                ),
                best_slot=1,
                best_resume_name="Base Profile",
                highest_score=55,
                key_match_summary="Rejected",
            )

    job1_id = _seed_one_job(repo, index=1)
    engine = JobMatchingBatchEngine(
        repo,
        resume_mgr,
        LowScoreEvaluator(),
        config=MatchingEngineConfig(match_threshold=70),
    )

    # Job 1 gets rejected
    report1 = await engine.run_batch()
    assert report1.rejected_count == 1
    assert len(repo.get_approved_jobs()) == 0

    # User adds a 2nd resume in slot 2
    resume_mgr.save_resume(2, "Specialist Profile", "# Deep ML", 5.0)

    # Seed job 2
    job2_id = _seed_one_job(repo, index=2)

    evaluator2 = LifecycleRecordingEvaluator()
    engine2 = JobMatchingBatchEngine(repo, resume_mgr, evaluator2)
    report2 = await engine2.run_batch()

    assert report2.total_processed == 1  # Only job 2 processed, job 1 skipped!
    assert report2.approved_count == 1

    # Verify evaluator2 only saw job 2 (job 1 stayed rejected)
    assert job1_id not in evaluator2.received_resumes
    assert job2_id in evaluator2.received_resumes
    assert len(evaluator2.received_resumes[job2_id]) == 2
    assert evaluator2.received_resumes[job2_id][1].years_of_experience == 5.0
