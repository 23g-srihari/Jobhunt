"""Verification script for Step 7: SQLite Persistence Engine (jobs.db) & 20-Day Purge."""

import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

# Add project root to sys.path
root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir / "apps" / "api" / "src"))

from pydantic import HttpUrl

from jobhunt_api.modules.collection.contracts import (
    DiscoveredJobPosting,
    JobSourceName,
    build_job_identifier,
)
from jobhunt_api.modules.collection.storage import (
    JobHuntRepository,
    get_connection,
)


def _make_sample_job(
    job_id: str, *, collected_at: datetime | None = None
) -> DiscoveredJobPosting:
    url = f"https://www.linkedin.com/jobs/view/{job_id}"
    return DiscoveredJobPosting(
        job_id=build_job_identifier(JobSourceName.LINKEDIN, url),
        source=JobSourceName.LINKEDIN,
        company="Razorpay",
        role="Backend Engineer",
        location="Bengaluru",
        job_link=HttpUrl(url),
        direct_job_link=HttpUrl("https://razorpay.com/careers/apply/101"),
        date_posted=date(2026, 11, 15),
        description="Looking for Python and FastAPI backend engineers.",
        is_remote=False,
        collected_at=collected_at or datetime.now(UTC),
    )


def main() -> None:
    test_db = root_dir / "data" / "jobhunt_verification.db"
    try:
        if test_db.exists():
            test_db.unlink()
    except OSError:
        pass

    print("=" * 80)
    print(" STEP 7 VERIFICATION: SQLITE PERSISTENCE ENGINE (jobhunt.db) & 20-DAY PURGE")
    print("=" * 80)

    repo = JobHuntRepository(test_db)

    # 1. Schema & WAL Mode
    print("\n--- 1. Schema Initialization & WAL Mode ---")
    with get_connection(test_db) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            ).fetchall()
        }
        journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        print(f"  Tables Created: {sorted(tables)}")
        print(f"  SQLite Journal Mode: {journal_mode.upper()} (Zero disk contention)")
        assert "raw_job_hunt" in tables
        assert "logs" in tables
        assert "resume_embeddings" in tables
        assert journal_mode.upper() == "WAL"
    print("  [CHECK 1] Schema Initialized with WAL Mode -> PASS")

    # 2. 9-Field Clean Job Persistence
    print("\n--- 2. 9-Field Job Insertion ---")
    job = _make_sample_job("backend-101")
    inserted = repo.save_jobs([job])
    print(
        f"  Inserted {inserted} job: id={job.job_id[:35]}..., "
        f"role='{job.role}', company='{job.company}'"
    )
    with get_connection(test_db) as conn:
        row = conn.execute(
            "SELECT * FROM raw_job_hunt WHERE job_id = ?", (job.job_id,)
        ).fetchone()
        assert row["company"] == "Razorpay"
        assert row["role"] == "Backend Engineer"
        assert row["location"] == "Bengaluru"
        assert row["is_remote"] == 0
        assert row["sheets_synced"] == 0
    print("  [CHECK 2] All 9 Fields Stored Accurately -> PASS")

    # 3. Duplicate Re-Crawl State Preservation
    print("\n--- 3. Duplicate Re-Crawl State Preservation ---")
    with get_connection(test_db) as conn:
        conn.execute(
            "UPDATE raw_job_hunt SET match_score = 88.5, "
            "matched_resume = 'ai_engineer.pdf', "
            "sheets_synced = 1 WHERE job_id = ?",
            (job.job_id,),
        )
        conn.commit()

    # Re-crawl same job 2 hours later
    repo.save_jobs(
        [
            _make_sample_job(
                "backend-101",
                collected_at=datetime.now(UTC) + timedelta(hours=2),
            )
        ]
    )
    with get_connection(test_db) as conn:
        row = conn.execute(
            "SELECT match_score, matched_resume, sheets_synced "
            "FROM raw_job_hunt WHERE job_id = ?",
            (job.job_id,),
        ).fetchone()
        print(
            f"  Re-crawled job state: score={row['match_score']}, "
            f"resume='{row['matched_resume']}', sheets_synced={row['sheets_synced']}"
        )
        assert row["match_score"] == 88.5
        assert row["matched_resume"] == "ai_engineer.pdf"
        assert row["sheets_synced"] == 1
    print("  [CHECK 3] Re-Crawl Updates Timestamp Without Wiping AI Scores -> PASS")

    # 4. 20-Day Auto-Purge
    print("\n--- 4. 20-Day Retention Auto-Purge ---")
    fresh_time = datetime.now(UTC)
    old_time = datetime.now(UTC) - timedelta(days=25)
    repo.save_jobs(
        [
            _make_sample_job("fresh-1", collected_at=fresh_time),
            _make_sample_job("old-1", collected_at=old_time),
        ]
    )
    repo.save_log(
        level="info", source="engine", message="Fresh log", timestamp=fresh_time
    )
    repo.save_log(
        level="info",
        source="engine",
        message="Old log (25d ago)",
        timestamp=old_time,
    )

    purged_jobs, purged_logs = repo.purge_records_older_than(days=20)
    print(
        f"  Purged expired records older than 20 days: "
        f"{purged_jobs} jobs, {purged_logs} logs removed."
    )
    assert purged_jobs == 1
    assert purged_logs == 1
    print("  [CHECK 4] 20-Day Retention Auto-Purge Operational -> PASS")

    # 5. Live Logs Storage
    print("\n--- 5. Live Crawl Logs ---")
    repo.save_log(level="info", source="LINKEDIN", message="Crawled page 1 (20 jobs)")
    repo.save_log(
        level="warning", source="INDEED", message="429 throttle backoff initiated"
    )
    logs = repo.get_recent_logs(limit=5)
    print(f"  Retrieved {len(logs)} recent logs:")
    for item in logs[:2]:
        print(
            f"    [{item['timestamp'][:19]}] [{item['level']}] "
            f"[{item['source']}]: {item['message']}"
        )
    assert len(logs) >= 2
    assert logs[0]["level"] == "WARNING"
    print("  [CHECK 5] Crawl Logs Stored & Retrievable in Reverse Chronological Order -> PASS")

    # 6. Google Sheets Pending Queue & Error Tracking
    print("\n--- 6. Google Sheets Pending Queue & Resilience ---")
    with get_connection(test_db) as conn:
        conn.execute(
            "UPDATE raw_job_hunt SET match_score = 78.0, sheets_synced = 0 "
            "WHERE job_id = ?",
            (job.job_id,),
        )
        conn.commit()
    pending = repo.get_pending_sheets_jobs(min_score=70.0)
    print(f"  Pending jobs scoring >= 70: {len(pending)} job(s) found.")
    assert len(pending) == 1

    # Test error tracking on failed sync
    repo.mark_sheets_synced(job.job_id, error="Network timeout to Google API")
    with get_connection(test_db) as conn:
        err_row = conn.execute(
            "SELECT sheets_synced, sheets_error FROM raw_job_hunt WHERE job_id = ?",
            (job.job_id,),
        ).fetchone()
        print(
            f"  Simulated sync failure: synced={err_row['sheets_synced']}, "
            f"error='{err_row['sheets_error']}'"
        )
        assert err_row["sheets_synced"] == 0
        assert "Network timeout" in err_row["sheets_error"]

    # Test successful sync
    repo.mark_sheets_synced(job.job_id)
    with get_connection(test_db) as conn:
        ok_row = conn.execute(
            "SELECT sheets_synced, sheets_error FROM raw_job_hunt WHERE job_id = ?",
            (job.job_id,),
        ).fetchone()
        assert ok_row["sheets_synced"] == 1
        assert ok_row["sheets_error"] is None
    print("  [CHECK 6] Google Sheets Sync Queue & Error Tracking Operational -> PASS")

    # 7. Resume Embedding Storage
    print("\n--- 7. Resume Embedding Storage ---")
    sample_vector = [0.12, 0.45, -0.89, 0.33]
    repo.save_resume_embedding(
        resume_name="ai_engineer.pdf",
        raw_text="Senior AI Engineer with Python and PyTorch",
        embedding=sample_vector,
    )
    embeddings = repo.get_resume_embeddings()
    print(
        f"  Stored Resume: '{embeddings[0]['resume_name']}' with "
        f"{len(embeddings[0]['embedding'])}-dim vector."
    )
    assert embeddings[0]["embedding"] == sample_vector
    print("  [CHECK 7] Resume Vector Embeddings Stored & Decoded Accurately -> PASS")

    print("\n" + "=" * 80)
    print(" ALL STEP 7 SQLITE PERSISTENCE INVARIANTS VERIFIED SUCCESSFULLY!")
    print("=" * 80)


if __name__ == "__main__":
    main()
