"""Verification script for Step 13: Live two-stage decoupled description enrichment."""

import random
import sys
import time
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir / "apps" / "api" / "src"))

from jobhunt_api.modules.collection.adapters.jobspy import JobSpyDescriptionFetcher
from jobhunt_api.modules.collection.runners import (
    EnricherPacing,
    JobDescriptionEnricher,
)
from jobhunt_api.modules.collection.storage import JobHuntRepository, get_connection


def verify_live_description_enrichment() -> None:
    db_path = root_dir / "data" / "jobhunt.db"
    repo = JobHuntRepository(db_path)

    print("=" * 80)
    print(" STEP 13 VERIFICATION: TWO-STAGE DECOUPLED DESCRIPTION ENRICHER")
    print(" Database: data/jobhunt.db")
    print("=" * 80)

    pending_jobs = repo.get_pending_description_jobs()
    print(
        f"\n[INFO] Currently {len(pending_jobs)} pending jobs needing description enrichment."
    )

    fetcher = JobSpyDescriptionFetcher()

    def human_pacing() -> float:
        delay = round(random.uniform(2.0, 3.5), 2)
        print(f"       [PACING] Simulating human reading pause: {delay}s...")
        return delay

    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=fetcher,
        pacing=EnricherPacing(jitter_fn=human_pacing, sleep_fn=time.sleep),
    )

    target_count = 6
    print(
        f"\n--- Running Live Description Enrichment (Batch Limit: {target_count}) ---"
    )
    start_time = time.monotonic()
    report = enricher.enrich_pending_jobs(limit=target_count, batch_size=target_count)
    total_elapsed = round(time.monotonic() - start_time, 2)

    print("\n" + "=" * 80)
    print(" ENRICHMENT RUN REPORT")
    print("=" * 80)
    print(f"  Total Processed:    {report.total_checked}")
    print(f"  Enriched:           {report.enriched_count}")
    print(f"  Unavailable:        {report.unavailable_count}")
    print(f"  Failed:             {report.failed_count}")
    print(f"  Duration:           {total_elapsed}s")

    print("\n--- Database Verification: Enriched Job Samples ---")
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "SELECT job_id, source, role, company, description, enriched_at "
            "FROM raw_job_hunt "
            "WHERE enrichment_status = 'ENRICHED' "
            "ORDER BY enriched_at DESC NULLS LAST, collected_at DESC "
            "LIMIT 6;"
        )
        rows = cursor.fetchall()
        for idx, row in enumerate(rows, 1):
            desc = row["description"] or ""
            desc_len = len(desc)
            preview = desc[:180].replace("\n", " ").strip()
            print(
                f"\n  {idx}. [{str(row['source']).upper()}] {row['role']} @ {row['company']}"
            )
            print(f"     ID:          {row['job_id']}")
            print(f"     Enriched At: {row['enriched_at']}")
            print(f"     Desc Length: {desc_len} characters")
            print(f"     Preview:     {preview}...")

    remaining = len(repo.get_pending_description_jobs())
    print(f"\n[INFO] Remaining jobs needing enrichment in data/jobhunt.db: {remaining}")
    print("=" * 80)


if __name__ == "__main__":
    verify_live_description_enrichment()
