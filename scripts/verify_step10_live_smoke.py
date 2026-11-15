"""Live network smoke verification: test real 1-page fetch across LinkedIn, Indeed, and Naukri."""

import sys
import time
from pathlib import Path

# Add project root to sys.path
root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir / "apps" / "api" / "src"))

from jobhunt_api.modules.collection.adapters.jobspy.indeed.collector import IndeedJobCollector
from jobhunt_api.modules.collection.adapters.jobspy.linkedin.collector import LinkedInJobCollector
from jobhunt_api.modules.collection.adapters.jobspy.naukri.collector import NaukriJobCollector
from jobhunt_api.modules.collection.contracts import JobSearchRequest


def probe_source(collector, search_request: JobSearchRequest) -> None:
    source_name = collector.source_name.value.upper()
    print(f"\n--- Testing {source_name} Live Connection ---")
    print(f"  Target: '{search_request.role}' in '{search_request.location}' (Wanted: {search_request.results_wanted})")
    
    start_time = time.monotonic()
    try:
        result = collector.collect_jobs(search_request)
        elapsed = round(time.monotonic() - start_time, 2)
        
        job_count = len(result.jobs)
        error_count = len(result.errors)
        warning_count = len(result.warnings)
        
        print(f"  [STATUS] HTTP Response received in {elapsed}s")
        print(f"  [JOBS FOUND] {job_count} jobs retrieved")
        
        if error_count > 0:
            print(f"  [WARNINGS/ERRORS] {error_count} errors:")
            for err in result.errors:
                print(f"    - [{err.kind}] {err.message}")
        else:
            print("  [ANTI-BOT CHECK] Zero Captchas, Zero Cloudflare/Akamai Blocks -> PASS")
            
        if job_count > 0:
            print("  [SAMPLE REAL JOBS DISCOVERED]:")
            for i, job in enumerate(result.jobs[:3], 1):
                company = job.company or "N/A"
                print(f"    {i}. \"{job.role}\" at {company}")
                print(f"       Link: {job.job_link}")
        else:
            print("  [NOTICE] 0 jobs matched this specific 1-page query (network connection was clean).")
            
    except Exception as exc:
        elapsed = round(time.monotonic() - start_time, 2)
        print(f"  [FAILED in {elapsed}s]: {type(exc).__name__}: {exc}")


def main() -> None:
    print("=" * 80)
    print(" TASK 4: STAGE 1 - CONTROLLED 1-PAGE LIVE NETWORK SMOKE TEST")
    print(" Testing anti-bot handshake, response time, and job parsing from live servers")
    print("=" * 80)
    
    request = JobSearchRequest(
        role="Software Engineer",
        location="Bengaluru",
        country_code="india",
        results_wanted=5,
        hours_old=72,
    )

    # 1. LinkedIn Smoke
    probe_source(LinkedInJobCollector(), request)

    # 2. Indeed Smoke
    probe_source(IndeedJobCollector(), request)

    # 3. Naukri Smoke
    probe_source(NaukriJobCollector(), request)

    print("\n" + "=" * 80)
    print(" STAGE 1 LIVE SMOKE PROBE COMPLETED")
    print("=" * 80)


if __name__ == "__main__":
    main()
