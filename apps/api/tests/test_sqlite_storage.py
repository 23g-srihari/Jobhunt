"""Automated tests for JobHunt SQLite storage repository."""

from datetime import UTC, datetime, timedelta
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
    job_id_suffix: str,
    collected_at: datetime | None = None,
    source: JobSourceName = JobSourceName.LINKEDIN,
) -> DiscoveredJobPosting:
    url = f"https://www.linkedin.com/jobs/view/{job_id_suffix}"
    job_id = build_job_identifier(source, url)
    return DiscoveredJobPosting(
        job_id=job_id,
        source=source,
        role="Software Engineer",
        company="Tech Corp",
        location="Bengaluru",
        job_link=HttpUrl(url),
        collected_at=collected_at or datetime.now(UTC),
    )


def test_schema_initialization_creates_all_tables_with_wal_mode(
    tmp_path: Path,
) -> None:
    """Database initialization creates raw_job_hunt and logs with WAL mode."""
    db_file = tmp_path / "jobhunt.db"
    init_database(db_file)

    with get_connection(db_file) as conn:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;"
        )
        tables = {row["name"] for row in cursor.fetchall()}
        assert "raw_job_hunt" in tables
        assert "logs" in tables
        assert "resume_embeddings" not in tables

        mode_cursor = conn.execute("PRAGMA journal_mode;")
        journal_mode = mode_cursor.fetchone()[0]
        assert journal_mode.upper() == "WAL"


def test_save_jobs_inserts_all_fields_successfully(tmp_path: Path) -> None:
    """All job fields and metadata insert accurately into raw_job_hunt."""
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


def test_save_jobs_on_duplicate_preserves_sync_state(
    tmp_path: Path,
) -> None:
    """Re-crawling a job updates collected_at but does not wipe sync status."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job = _make_sample_job("job-202")
    repo.save_jobs([job])

    # Simulate Google Sheets sync
    repo.mark_sheets_synced(job.job_id)

    # Re-scrape the same job 2 hours later
    updated_job = _make_sample_job(
        "job-202", collected_at=datetime.now(UTC) + timedelta(hours=2)
    )
    repo.save_jobs([updated_job])

    with get_connection(repo.db_path) as conn:
        cursor = conn.execute(
            "SELECT sheets_synced, collected_at FROM raw_job_hunt WHERE job_id = ?",
            (job.job_id,),
        )
        row = cursor.fetchone()
        assert row["sheets_synced"] == 1
        assert row["collected_at"] == updated_job.collected_at.isoformat()


def test_save_log_and_get_recent_logs(tmp_path: Path) -> None:
    """Structured log messages are saved and read back in order."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    repo.save_log(level="info", source="planner", message="Plan created")
    repo.save_log(level="warn", source="indeed", message="Throttling detected")

    logs = repo.get_recent_logs(limit=10)
    assert len(logs) == 2
    assert logs[0]["message"] == "Throttling detected"
    assert logs[0]["level"] == "WARN"
    assert logs[0]["source"] == "INDEED"
    assert logs[1]["message"] == "Plan created"


def test_twenty_day_retention_purge(tmp_path: Path) -> None:
    """Records older than 20 days are permanently purged from jobs and logs."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    now = datetime.now(UTC)
    old_time = now - timedelta(days=25)

    job_recent = _make_sample_job("recent-1", collected_at=now)
    job_old = _make_sample_job("old-1", collected_at=old_time)
    repo.save_jobs([job_recent, job_old])

    repo.save_log(
        level="info",
        source="system",
        message="Recent event",
        timestamp=now,
    )
    repo.save_log(
        level="info",
        source="system",
        message="Old event",
        timestamp=old_time,
    )

    purged_jobs, purged_logs = repo.purge_records_older_than(days=20)
    assert purged_jobs == 1
    assert purged_logs == 1

    remaining_jobs = repo.get_jobs(limit=10)
    assert len(remaining_jobs) == 1
    assert remaining_jobs[0]["job_id"] == job_recent.job_id

    remaining_logs = repo.get_recent_logs(limit=10)
    assert len(remaining_logs) == 1
    assert remaining_logs[0]["message"] == "Recent event"


def test_sheets_pending_jobs_and_sync_marking(tmp_path: Path) -> None:
    """Unsynced jobs appear in pending sheets queue; syncing marks them."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job_1 = _make_sample_job("job-1")
    job_2 = _make_sample_job("job-2")
    repo.save_jobs([job_1, job_2])

    pending = repo.get_pending_sheets_jobs(limit=10)
    assert len(pending) == 2

    # Mark as successfully synced
    repo.mark_sheets_synced(job_1.job_id)

    pending_after = repo.get_pending_sheets_jobs(limit=10)
    assert len(pending_after) == 1
    assert pending_after[0]["job_id"] == job_2.job_id


def test_pending_description_jobs_and_update(tmp_path: Path) -> None:
    """Jobs without descriptions are returned and updating sets description."""
    repo = JobHuntRepository(tmp_path / "jobhunt.db")
    job_1 = _make_sample_job("job-desc-1")
    job_2 = _make_sample_job("job-desc-2")
    repo.save_jobs([job_1, job_2])

    pending = repo.get_pending_description_jobs()
    assert len(pending) == 2

    repo.update_job_description(job_1.job_id, "Senior Python engineer with AWS.")

    pending_after = repo.get_pending_description_jobs()
    assert len(pending_after) == 1
    assert pending_after[0]["job_id"] == job_2.job_id

    with get_connection(repo.db_path) as conn:
        cursor = conn.execute(
            "SELECT description FROM raw_job_hunt WHERE job_id = ?",
            (job_1.job_id,),
        )
        row = cursor.fetchone()
        assert row["description"] == "Senior Python engineer with AWS."
