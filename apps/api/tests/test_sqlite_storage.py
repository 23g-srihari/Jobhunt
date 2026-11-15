"""Automated tests for SQLite persistence, 20-day purge, and logs."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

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


def _make_sample_job(
    job_id: str,
    *,
    source: JobSourceName = JobSourceName.LINKEDIN,
    role: str = "Software Engineer",
    collected_at: datetime | None = None,
) -> DiscoveredJobPosting:
    url = f"https://www.linkedin.com/jobs/view/{job_id}"
    return DiscoveredJobPosting(
        job_id=build_job_identifier(source, url),
        source=source,
        company="Tech Corp",
        role=role,
        location="Bengaluru",
        job_link=HttpUrl(url),
        direct_job_link=HttpUrl(f"https://company.com/apply/{job_id}"),
        date_posted=date(2026, 11, 15),
        description="# Job Description\nJoin our backend engineering team.",
        is_remote=False,
        collected_at=collected_at or datetime.now(UTC),
    )


def test_schema_initialization_creates_all_tables_with_wal_mode(
    tmp_path: Path,
) -> None:
    """Database initialization creates raw_job_hunt, logs, resume_embeddings."""
    db_file = tmp_path / "jobhunt.db"
    init_database(db_file)

    with get_connection(db_file) as conn:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;"
        )
        tables = {row["name"] for row in cursor.fetchall()}
        assert "raw_job_hunt" in tables
        assert "logs" in tables
        assert "resume_embeddings" in tables

        mode_cursor = conn.execute("PRAGMA journal_mode;")
        journal_mode = mode_cursor.fetchone()[0]
        assert journal_mode.upper() == "WAL"


def test_save_jobs_inserts_all_fields_successfully(tmp_path: Path) -> None:
    """All 9 job fields and metadata insert accurately into raw_job_hunt."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job = _make_sample_job("job-101")
    count = repo.save_jobs([job])
    assert count == 1

    with get_connection(repo.db_path) as conn:
        cursor = conn.execute(
            "SELECT * FROM raw_job_hunt WHERE job_id = ?", (job.job_id,)
        )
        row = cursor.fetchone()
        assert row is not None
        assert row["source"] == "linkedin"
        assert row["role"] == "Software Engineer"
        assert row["company"] == "Tech Corp"
        assert row["location"] == "Bengaluru"
        assert "https://www.linkedin.com" in row["job_link"]
        assert row["is_remote"] == 0
        assert row["sheets_synced"] == 0
        assert row["match_score"] is None


def test_save_jobs_on_duplicate_preserves_match_score_and_sync_state(
    tmp_path: Path,
) -> None:
    """Re-crawling a job updates collected_at but does not wipe AI match score."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job = _make_sample_job("job-202")
    repo.save_jobs([job])

    # Simulate AI scoring and Google Sheets sync
    with get_connection(repo.db_path) as conn:
        conn.execute(
            "UPDATE raw_job_hunt SET match_score = 88.5, matched_resume = 'ai.pdf', "
            "sheets_synced = 1 WHERE job_id = ?",
            (job.job_id,),
        )
        conn.commit()

    # Re-scrape the same job 2 hours later
    updated_job = _make_sample_job(
        "job-202", collected_at=datetime.now(UTC) + timedelta(hours=2)
    )
    repo.save_jobs([updated_job])

    with get_connection(repo.db_path) as conn:
        cursor = conn.execute(
            "SELECT match_score, matched_resume, sheets_synced "
            "FROM raw_job_hunt WHERE job_id = ?",
            (job.job_id,),
        )
        row = cursor.fetchone()
        assert row["match_score"] == 88.5
        assert row["matched_resume"] == "ai.pdf"
        assert row["sheets_synced"] == 1


def test_purge_records_older_than_twenty_days_removes_expired_rows(
    tmp_path: Path,
) -> None:
    """Jobs and logs older than 20 days are permanently purged."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")

    # Insert fresh job and 25-day old job
    fresh_time = datetime.now(UTC)
    old_time = datetime.now(UTC) - timedelta(days=25)

    fresh_job = _make_sample_job("fresh-job", collected_at=fresh_time)
    old_job = _make_sample_job("old-job", collected_at=old_time)
    repo.save_jobs([fresh_job, old_job])

    repo.save_log(
        level="info", source="engine", message="Fresh log", timestamp=fresh_time
    )
    repo.save_log(
        level="info", source="engine", message="Old log", timestamp=old_time
    )

    purged_jobs, purged_logs = repo.purge_records_older_than(days=20)
    assert purged_jobs == 1
    assert purged_logs == 1

    with get_connection(repo.db_path) as conn:
        job_count = conn.execute("SELECT COUNT(*) FROM raw_job_hunt").fetchone()[0]
        log_count = conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0]
        assert job_count == 1
        assert log_count == 1


def test_save_and_retrieve_recent_logs_order_by_timestamp(tmp_path: Path) -> None:
    """Logs are stored and retrieved in reverse chronological order."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    repo.save_log(level="info", source="linkedin", message="Fetched page 1")
    repo.save_log(level="warning", source="indeed", message="429 throttle backoff")

    logs = repo.get_recent_logs(limit=10)
    assert len(logs) == 2
    assert logs[0]["message"] == "429 throttle backoff"
    assert logs[0]["level"] == "WARNING"
    assert logs[1]["message"] == "Fetched page 1"


def test_sheets_pending_jobs_and_sync_marking(tmp_path: Path) -> None:
    """Jobs scoring >= 70 appear in pending sheets queue; syncing removes them."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job_high = _make_sample_job("high-score")
    job_low = _make_sample_job("low-score")
    repo.save_jobs([job_high, job_low])

    with get_connection(repo.db_path) as conn:
        conn.execute(
            "UPDATE raw_job_hunt SET match_score = 85.0 WHERE job_id = ?",
            (job_high.job_id,),
        )
        conn.execute(
            "UPDATE raw_job_hunt SET match_score = 62.0 WHERE job_id = ?",
            (job_low.job_id,),
        )
        conn.commit()

    pending = repo.get_pending_sheets_jobs(min_score=70.0)
    assert len(pending) == 1
    assert pending[0]["job_id"] == job_high.job_id

    # Mark as successfully synced
    repo.mark_sheets_synced(job_high.job_id)
    assert len(repo.get_pending_sheets_jobs(min_score=70.0)) == 0


def test_resume_embedding_storage_and_retrieval(tmp_path: Path) -> None:
    """Resume embeddings are stored as JSON vectors and retrieved cleanly."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    vector = [0.12, 0.45, -0.89, 0.33]
    repo.save_resume_embedding(
        resume_name="ai_engineer.pdf",
        raw_text="Experienced in LLMs and Python.",
        embedding=vector,
    )

    embeddings = repo.get_resume_embeddings()
    assert len(embeddings) == 1
    assert embeddings[0]["resume_name"] == "ai_engineer.pdf"
    assert embeddings[0]["embedding"] == vector
