"""Exhaustive tests for AI approved jobs storage, crash resilience, and constraints."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import HttpUrl

from jobhunt_api.modules.collection.contracts import (
    DiscoveredJobPosting,
    JobSourceName,
    build_job_identifier,
)
from jobhunt_api.modules.collection.storage import (
    ApprovedJobRecord,
    JobHuntRepository,
    get_connection,
)


def _make_sample_job(
    job_id_suffix: str,
    description: str | None = (
        "Senior Backend Engineer with 8+ years experience in Python and AWS."
    ),
) -> DiscoveredJobPosting:
    url = f"https://www.linkedin.com/jobs/view/{job_id_suffix}"
    job_id = build_job_identifier(JobSourceName.LINKEDIN, url)
    return DiscoveredJobPosting(
        job_id=job_id,
        source=JobSourceName.LINKEDIN,
        role="Senior Backend Engineer",
        company="Global Tech",
        location="Bengaluru",
        job_link=HttpUrl(url),
        description=description,
        collected_at=datetime.now(UTC),
    )


def test_save_jobs_initializes_ai_status_to_pending(tmp_path: Path) -> None:
    """New jobs are inserted with ai_status='PENDING' and ai_evaluated_at=None."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job = _make_sample_job("job-ai-1")
    repo.save_jobs([job])

    with get_connection(repo.db_path) as conn:
        row = conn.execute(
            "SELECT ai_status, ai_evaluated_at FROM raw_job_hunt WHERE job_id = ?",
            (job.job_id,),
        ).fetchone()
        assert row is not None
        assert row["ai_status"] == "PENDING"
        assert row["ai_evaluated_at"] is None


def test_duplicate_crawl_preserves_ai_status(tmp_path: Path) -> None:
    """Re-crawling an already approved or rejected job does not reset ai_status."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job = _make_sample_job("job-ai-2")
    repo.save_jobs([job])

    # Simulate AI evaluation -> APPROVED
    scores = json.dumps([{"slot": 1, "score": 85}])
    approved_record = ApprovedJobRecord(
        matched_slot=1,
        matched_name="Senior Java",
        score=85,
        rationale="Great fit",
        all_scores_json=scores,
    )
    repo.save_ai_evaluation_result(
        job.job_id,
        "APPROVED",
        approved_record=approved_record,
    )

    # Re-scrape 3 hours later
    updated_job = _make_sample_job("job-ai-2")
    repo.save_jobs([updated_job])

    with get_connection(repo.db_path) as conn:
        row = conn.execute(
            "SELECT ai_status, ai_evaluated_at FROM raw_job_hunt WHERE job_id = ?",
            (job.job_id,),
        ).fetchone()
        assert row is not None
        assert row["ai_status"] == "APPROVED"
        assert row["ai_evaluated_at"] is not None


def test_get_pending_ai_jobs_filters_only_enriched_meaningful_jobs(
    tmp_path: Path,
) -> None:
    """get_pending_ai_jobs filters only ENRICHED jobs with descriptions >= 50 chars."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    valid_desc = "Valid long description with 8+ years of backend systems in Python."
    job_enriched = _make_sample_job("enriched-1", description=valid_desc)
    job_short = _make_sample_job("short-2", description="Short")
    job_none = _make_sample_job("none-3", description=None)

    repo.save_jobs([job_enriched, job_short, job_none])

    pending = repo.get_pending_ai_jobs(limit=10)
    assert len(pending) == 1
    assert pending[0]["job_id"] == job_enriched.job_id


def test_approved_job_score_constraint_enforced_by_db(tmp_path: Path) -> None:
    """Inserting a score < 70 or > 100 raises sqlite3.IntegrityError."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job = _make_sample_job("job-boundary")
    repo.save_jobs([job])

    with (
        pytest.raises(sqlite3.IntegrityError),
        get_connection(repo.db_path) as conn,
    ):
        conn.execute(
            """
            INSERT INTO ai_approved_jobs (
                job_id, matched_resume_slot, matched_resume_name,
                match_score, match_rationale, all_scores_json, created_at
            ) VALUES (?, 1, 'Test', 69, 'Too low', '[]', datetime('now'))
            """,
            (job.job_id,),
        )


def test_save_ai_evaluation_rejected_does_not_insert_approved(
    tmp_path: Path,
) -> None:
    """When ai_status='REJECTED', ai_status updates but no row added to approved."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job = _make_sample_job("job-rejected")
    repo.save_jobs([job])

    repo.save_ai_evaluation_result(
        job.job_id,
        "REJECTED",
        ai_score=45,
        ai_remark="Under-experienced: Job requires 5+ years, candidate has 1.5 years.",
    )

    approved = repo.get_approved_jobs()
    assert len(approved) == 0

    with get_connection(repo.db_path) as conn:
        row = conn.execute(
            "SELECT ai_status, ai_score, ai_remark FROM raw_job_hunt WHERE job_id = ?",
            (job.job_id,),
        ).fetchone()
        assert row is not None
        assert row["ai_status"] == "REJECTED"
        assert row["ai_score"] == 45
        assert "Under-experienced" in str(row["ai_remark"])


def test_cascade_delete_purges_approved_jobs(tmp_path: Path) -> None:
    """Purging 20-day old jobs cascades and deletes corresponding ai_approved_jobs."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    old_time = datetime.now(UTC) - timedelta(days=25)
    url = "https://www.linkedin.com/jobs/view/old-approved"
    job_id = build_job_identifier(JobSourceName.LINKEDIN, url)
    old_job = DiscoveredJobPosting(
        job_id=job_id,
        source=JobSourceName.LINKEDIN,
        role="Old Engineer",
        company="Ancient Corp",
        location="Bengaluru",
        job_link=HttpUrl(url),
        description="Senior description text for testing cascade.",
        collected_at=old_time,
    )
    repo.save_jobs([old_job])

    scores = json.dumps([{"slot": 1, "score": 90}])
    record = ApprovedJobRecord(
        matched_slot=1,
        matched_name="Java Lead",
        score=90,
        rationale="Strong match",
        all_scores_json=scores,
    )
    repo.save_ai_evaluation_result(
        job_id,
        "APPROVED",
        approved_record=record,
    )
    assert len(repo.get_approved_jobs()) == 1

    # Purge records older than 20 days
    purged_jobs, _ = repo.purge_records_older_than(days=20)
    assert purged_jobs == 1

    # Verify ai_approved_jobs was cascaded and emptied
    assert len(repo.get_approved_jobs()) == 0


def test_toggle_job_applied(tmp_path: Path) -> None:
    """Toggling applied status sets is_applied flag and applied_at timestamp."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job = _make_sample_job("job-apply-toggle")
    repo.save_jobs([job])

    scores = json.dumps([{"slot": 1, "score": 88}])
    record = ApprovedJobRecord(
        matched_slot=1,
        matched_name="Fullstack Lead",
        score=88,
        rationale="Matched Spring Boot",
        all_scores_json=scores,
    )
    repo.save_ai_evaluation_result(
        job.job_id,
        "APPROVED",
        approved_record=record,
    )

    # Initial state: is_applied == 0
    approved = repo.get_approved_jobs()
    assert approved[0]["is_applied"] == 0
    assert approved[0]["applied_at"] is None

    # Toggle to applied
    ok = repo.toggle_job_applied(job.job_id, is_applied=True)
    assert ok is True
    applied_list = repo.get_approved_jobs(applied_only=True)
    assert len(applied_list) == 1
    assert applied_list[0]["is_applied"] == 1
    assert applied_list[0]["applied_at"] is not None

    # Toggle back to unapplied
    repo.toggle_job_applied(job.job_id, is_applied=False)
    unapplied_list = repo.get_approved_jobs(applied_only=False)
    assert len(unapplied_list) == 1
    assert unapplied_list[0]["is_applied"] == 0
    assert unapplied_list[0]["applied_at"] is None


def test_approved_job_stores_all_intelligence_fields(tmp_path: Path) -> None:
    """Verify storage and retrieval of full career intelligence fields."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job = _make_sample_job("job-intel")
    repo.save_jobs([job])

    skills = json.dumps(["Python", "FastAPI", "PostgreSQL", "AWS"])
    gaps = json.dumps(["Kubernetes"])
    topics = json.dumps(["Asyncio Event Loop", "Indexing in PostgreSQL"])
    rounds = json.dumps([{"round_number": 1, "round_name": "Screen"}])

    record = ApprovedJobRecord(
        matched_slot=2,
        matched_name="Senior Backend Python",
        score=92,
        rationale="Top tier fit with 4.5 years experience.",
        all_scores_json=json.dumps([{"slot": 2, "score": 92}]),
        experience_required_range="3 - 5 Years",
        top_matching_skills_json=skills,
        critical_gaps_json=gaps,
        salary_estimate="₹28,00,000 - ₹38,00,000 CTC",
        interview_prep_topics_json=topics,
        interview_rounds_json=rounds,
        referral_message="Hi [Name], I noticed the Senior Backend opening...",
    )
    repo.save_ai_evaluation_result(
        job.job_id,
        "APPROVED",
        approved_record=record,
    )

    rows = repo.get_approved_jobs()
    assert len(rows) == 1
    saved = rows[0]
    assert saved["matched_resume_slot"] == 2
    assert saved["matched_resume_name"] == "Senior Backend Python"
    assert saved["match_score"] == 92
    assert saved["experience_required_range"] == "3 - 5 Years"
    assert "Top tier fit" in str(saved["match_rationale"])
    assert "FastAPI" in str(saved["top_matching_skills"])
    assert "Kubernetes" in str(saved["critical_gaps"])
    assert "₹28,00,000" in str(saved["salary_estimate"])
    assert "Asyncio Event Loop" in str(saved["interview_prep_topics"])
    assert "Screen" in str(saved["interview_rounds_json"])
    assert "Senior Backend opening" in str(saved["referral_message"])
