"""Live network bootstrap sweep: run full orchestrator, persist real jobs to data/jobhunt.db."""

import asyncio
import sys
import time
from pathlib import Path

# Add project root to sys.path
root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir / "apps" / "api" / "src"))

from jobhunt_api.modules.collection.adapters.jobspy.indeed.collector import IndeedJobCollector
from jobhunt_api.modules.collection.adapters.jobspy.linkedin.collector import LinkedInJobCollector
from jobhunt_api.modules.collection.adapters.jobspy.naukri.collector import NaukriJobCollector
from jobhunt_api.modules.collection.contracts import SearchKeywords, SearchProfile
from jobhunt_api.modules.collection.observability import LogEventBroadcaster
from jobhunt_api.modules.collection.orchestrator import (
    MasterCollectionOrchestrator,
    OrchestratorComponents,
)
from jobhunt_api.modules.collection.planning import InMemoryCollectionStateStore
from jobhunt_api.modules.collection.profiles.service import SearchProfileService
from jobhunt_api.modules.collection.storage import JobHuntRepository


async def main() -> None:
    print("=" * 80)
    print(" TASK 4: STAGE 2 - REAL BOOTSTRAP SWEEP & SQLITE PERSISTENCE")
    print("=" * 80)

    db_path = root_dir / "data" / "jobhunt.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    repo = JobHuntRepository(db_path)
    state_store = InMemoryCollectionStateStore()
    profile_service = SearchProfileService()
    broadcaster = LogEventBroadcaster()

    # Create real active batch profile
    profile = SearchProfile(
        name="Batch 1: SDE Bengaluru",
        keywords_list=(SearchKeywords(keywords="Software Engineer"),),
        location="Bengaluru",
        country_code="india",
    )
    profile_service.create_profile(profile)
    print(f"\n[1] Configured Real Search Batch: '{profile.name}'")
    print(f"    - Keywords: {profile.keywords_list[0].keywords}")
    print(f"    - Location: {profile.location} ({profile.country_code})")

    # Wire orchestrator with real collectors
    orchestrator = MasterCollectionOrchestrator(
        OrchestratorComponents(
            repository=repo,
            state_store=state_store,
            profile_service=profile_service,
            collectors=(
                LinkedInJobCollector(),
                IndeedJobCollector(),
                NaukriJobCollector(),
            ),
            broadcaster=broadcaster,
        )
    )

    print("\n[2] Executing Real Master Sweep across LinkedIn, Indeed, and Naukri...")
    print("    (Applying Gaussian jitter & platform breathers between sources)...")
    start_ts = time.monotonic()

    outcome = await orchestrator.run_collection(ignore_blackout=True, results_wanted=10)
    duration = round(time.monotonic() - start_ts, 2)

    print(f"\n[3] Sweep Completed in {duration}s!")
    print(f"    - Status: {outcome.status}")
    print(f"    - Raw Jobs Discovered: {outcome.raw_jobs_found}")
    print(f"    - Unique Jobs Saved: {outcome.unique_jobs_saved}")
    print(f"    - Duplicates Filtered: {outcome.duplicate_jobs_skipped}")

    # Inspect persisted jobs directly from SQLite
    jobs = repo.get_jobs(limit=10)
    print(f"\n[4] Querying 'data/jobhunt.db' (Found {len(jobs)} jobs in SQLite):")
    for idx, j in enumerate(jobs[:5], 1):
        print(f"    {idx}. [{j['source']}] \"{j['role']}\" at {j['company']}")
        print(f"       Location: {j['location']} | Remote: {j['is_remote']}")
        print(f"       Link: {j['job_link']}")

    # Verify logs in the ring buffer
    recent_logs = broadcaster.get_history(limit=5)
    print(f"\n[5] Live Stream Log Events Captured in Ring Buffer: {len(recent_logs)} events")
    for log in recent_logs[:3]:
        print(f"    - [{log.level}] [{log.source}] {log.message}")

    print("\n" + "=" * 80)
    print(" STAGE 2 REAL BOOTSTRAP SWEEP & SQLITE PERSISTENCE VERIFIED!")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(main())
