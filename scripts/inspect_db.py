"""Inspect real data in data/jobhunt.db: job counts, source breakdown, and sample records."""

import sqlite3
import sys
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
db_path = root_dir / "data" / "jobhunt.db"


def main() -> None:
    if not db_path.exists():
        print(f"Database file not found at: {db_path}")
        sys.exit(1)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    print("=" * 80)
    print(" SQLITE DATABASE INSPECTION: data/jobhunt.db")
    print("=" * 80)

    # 1. Total Count
    cursor.execute("SELECT COUNT(*) AS total FROM raw_job_hunt")
    total_jobs = cursor.fetchone()["total"]
    print(f"\n[1] Total Jobs Persisted: {total_jobs}")

    # 2. Source Breakdown
    cursor.execute("SELECT source, COUNT(*) AS cnt FROM raw_job_hunt GROUP BY source ORDER BY cnt DESC")
    breakdown = cursor.fetchall()
    print("\n[2] Source Breakdown:")
    for row in breakdown:
        print(f"    - {row['source'].upper():<10}: {row['cnt']} jobs")

    # 3. Recent Discovered Jobs
    cursor.execute("""
        SELECT job_id, source, role, company, location, is_remote, job_link, collected_at
        FROM raw_job_hunt
        ORDER BY collected_at DESC
        LIMIT 10
    """)
    recent_jobs = cursor.fetchall()
    print(f"\n[3] Latest {len(recent_jobs)} Jobs in Database:")
    for i, j in enumerate(recent_jobs, 1):
        remote_str = "Remote" if j["is_remote"] else "On-site"
        print(f"\n  {i}. [{j['source'].upper()}] \"{j['role']}\"")
        print(f"     Company : {j['company'] or 'N/A'}")
        print(f"     Location: {j['location']} ({remote_str})")
        print(f"     Link    : {j['job_link']}")
        print(f"     Added At: {j['collected_at']}")

    # 4. Logs count
    cursor.execute("SELECT COUNT(*) AS log_count FROM logs")
    log_count = cursor.fetchone()["log_count"]
    print(f"\n[4] Total Crawl Log Events Stored: {log_count}")

    print("\n" + "=" * 80)
    conn.close()


if __name__ == "__main__":
    main()
