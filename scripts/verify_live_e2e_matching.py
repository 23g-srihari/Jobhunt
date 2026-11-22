"""Live end-to-end verification script: scrapes 5 jobs from LinkedIn, Indeed, and Naukri, enriches, and evaluates with OpenRouter."""

import argparse
import asyncio
import os
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

# Add project root to sys.path
root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir / "apps" / "api" / "src"))

from jobhunt_api.modules.collection.adapters.jobspy.description_fetcher import JobSpyDescriptionFetcher
from jobhunt_api.modules.collection.adapters.jobspy.indeed.collector import IndeedJobCollector
from jobhunt_api.modules.collection.adapters.jobspy.linkedin.collector import LinkedInJobCollector
from jobhunt_api.modules.collection.adapters.jobspy.naukri.collector import NaukriJobCollector
from jobhunt_api.modules.collection.contracts import JobSearchRequest
from jobhunt_api.modules.collection.observability import LogEventBroadcaster
from jobhunt_api.modules.collection.runners import EnricherPacing, JobDescriptionEnricher
from jobhunt_api.modules.collection.storage import JobHuntRepository, init_database
from jobhunt_api.modules.matching.adapters.openrouter import OpenRouterEvaluator
from jobhunt_api.modules.matching.contracts import MatchingEngineConfig
from jobhunt_api.modules.matching.service import JobMatchingBatchEngine
from jobhunt_api.modules.matching.settings import MatchingSettingsManager, MatchingSettingsUpdate
from jobhunt_api.modules.resumes import ResumeStorageManager

SAMPLE_1YR_RESUME = """# Junior Python & AI Engineer
## Profile Summary
Software Engineer with 1 year of professional experience building backend Python APIs and LLM-powered applications using Retrieval-Augmented Generation (RAG).

## Technical Skills
- Programming: Python 3.12, SQL, Bash
- AI & LLM: Retrieval-Augmented Generation (RAG), LangChain, LlamaIndex, Vector Databases (ChromaDB, Pinecone), Prompt Engineering
- Web & Backend: FastAPI, Pydantic, RESTful APIs, asyncio
- Databases & Infrastructure: PostgreSQL, SQLite, Redis, Docker, Git

## Professional Experience
### Junior AI / Python Engineer | TechLabs Inc. (1 Year)
- Built production RAG pipelines for semantic search over unstructured technical documents using LangChain, ChromaDB, and embeddings.
- Developed high-performance REST APIs in FastAPI with Pydantic validation, achieving sub-100ms response times.
- Integrated LLM orchestration for automated document summarization and query rewriting.
- Managed PostgreSQL database schemas and automated container workflows with Docker.
"""


def _log(level: str, source: str, message: str) -> None:
    now_str = datetime.now(UTC).strftime("%H:%M:%S")
    print(f"[{now_str}] [{level:<7}] [{source:<14}] {message}")


async def run_live_verification(api_key: str, model: str, role: str, location: str, count: int) -> None:
    db_path = root_dir / "data" / "e2e_verify.db"
    resumes_dir = root_dir / "data" / "e2e_resumes"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    resumes_dir.mkdir(parents=True, exist_ok=True)

    init_database(db_path)
    repo = JobHuntRepository(db_path)
    broadcaster = LogEventBroadcaster()

    def _resume_log(lvl: str, msg: str) -> None:
        _log(lvl, "RESUME_MANAGER", msg)
        repo.save_log(level=lvl, source="RESUME_MANAGER", message=msg)

    resume_mgr = ResumeStorageManager(
        db_path=db_path,
        storage_dir=resumes_dir,
        log_emitter=_resume_log,
    )

    # 1. Seed Resume
    print("\n" + "=" * 80)
    print("STEP 1: SEEDING 1-YEAR PYTHON & RAG/AI RESUME IN SLOT 1")
    print("=" * 80)
    resume = resume_mgr.save_resume(
        slot=1,
        custom_name="Junior Python RAG Engineer",
        raw_markdown=SAMPLE_1YR_RESUME,
        years_of_experience=1.0,
    )
    print(f"  Slot: {resume.slot} | Name: '{resume.custom_name}' | Experience: {resume.years_of_experience} yr | Chars: {resume.char_count}")

    # 2. Scrape Live Jobs across 3 sources
    print("\n" + "=" * 80)
    print(f"STEP 2: SCRAPING {count} LIVE JOBS EACH FROM LINKEDIN, INDEED, AND NAUKRI FOR '{role}'")
    print("=" * 80)
    req = JobSearchRequest(
        role=role,
        location=location,
        country_code="india",
        hours_old=168,
        results_wanted=count,
    )

    discovered_jobs = []
    collectors = [IndeedJobCollector(), LinkedInJobCollector(), NaukriJobCollector()]
    for collector in collectors:
        src_name = collector.source_name.value.upper()
        _log("INFO", src_name, f"Querying live network for '{role}' (target: {count} jobs)...")
        t0 = time.monotonic()
        try:
            res = collector.collect_jobs(req)
            dur = round(time.monotonic() - t0, 2)
            _log("INFO", src_name, f"Fetched {len(res.jobs)} raw jobs in {dur}s (errors: {len(res.errors)})")
            count_from_source = 0
            for j in res.jobs:
                if count_from_source < count:
                    discovered_jobs.append(j)
                    count_from_source += 1
        except Exception as exc:
            _log("WARNING", src_name, f"Failed fetch: {exc}")

    if not discovered_jobs:
        print("  [ERROR] No live jobs could be retrieved from network. Check internet connectivity.")
        return

    saved_count = repo.save_jobs(discovered_jobs)
    _log("INFO", "STORAGE", f"Saved {saved_count} unique live jobs to SQLite: {db_path.name}")
    for idx, j in enumerate(discovered_jobs, 1):
        print(f"  {idx}. [{j.source.value.upper()}] \"{j.role}\" at {j.company} ({j.location})")
        print(f"     Link: {j.job_link}")

    # 3. Description Enrichment
    print("\n" + "=" * 80)
    print("STEP 3: RUNNING HUMAN-PACED DESCRIPTION ENRICHMENT")
    print("=" * 80)
    fetcher = JobSpyDescriptionFetcher()
    enricher = JobDescriptionEnricher(
        repository=repo,
        fetcher=fetcher,
        broadcaster=broadcaster,
        pacing=EnricherPacing(jitter_fn=lambda: 1.0),
    )
    report = enricher.enrich_pending_jobs(limit=len(discovered_jobs))
    _log("INFO", "ENRICHER", f"Enrichment report: {report.enriched_count} enriched, {report.failed_count} failed in {report.duration_seconds}s")

    # 4. AI Matching with OpenRouter
    print("\n" + "=" * 80)
    print(f"STEP 4: RUNNING PARALLEL AI EVALUATION VIA OPENROUTER ({model})")
    print("=" * 80)

    settings_path = root_dir / "data" / "e2e_matching_settings.json"
    settings_mgr = MatchingSettingsManager(settings_path=settings_path)
    settings_mgr.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key=api_key,
            selected_model=model,
            fallback_model="baidu/ernie-5.5-flash-preview:free",
            concurrency=2,
            match_threshold=65,
        )
    )

    def _matching_log(lvl: str, msg: str) -> None:
        _log(lvl, "AI_MATCHER", msg)
        repo.save_log(level=lvl, source="AI_MATCHER", message=msg)

    evaluator = OpenRouterEvaluator(
        api_key=api_key,
        selected_model=model,
        log_emitter=_matching_log,
    )
    config = MatchingEngineConfig(
        concurrency=2,
        match_threshold=65,
        settings_manager=settings_mgr,
    )
    engine = JobMatchingBatchEngine(
        repository=repo,
        resume_manager=resume_mgr,
        evaluator=evaluator,
        config=config,
        log_emitter=_matching_log,
    )

    batch_report = await engine.run_batch(limit=len(discovered_jobs))
    print("\n" + "=" * 80)
    print(f"BATCH EVALUATION SUMMARY: {batch_report.total_processed} processed ({batch_report.approved_count} approved, {batch_report.rejected_count} rejected) in {batch_report.duration_seconds}s")
    print("=" * 80)

    # 5. Display Tactical Results
    approved_jobs = repo.get_approved_jobs(min_score=0)
    print(f"\nTACTICAL EVALUATION BREAKDOWN:")
    if approved_jobs:
        for idx, item in enumerate(approved_jobs, 1):
            status_tag = "APPROVED [PASS]" if item["match_score"] >= 65 else "REJECTED"
            print(f"\n--- Approved Job #{idx}: {item['role']} @ {item['company']} ---")
            print(f"  Source: {item['source'].upper()} | Link: {item['job_link']}")
            print(f"  Verdict: {status_tag} | Match Score: {item['match_score']}/100")
            print(f"  Matched Resume: Slot {item['matched_resume_slot']} ({item['matched_resume_name']})")
            print(f"  Rationale: {item['match_rationale']}")
            print(f"  Salary Estimate: {item.get('salary_estimate', 'N/A')}")
            if item.get("top_matching_skills"):
                print(f"  Matching Skills: {item['top_matching_skills']}")
            if item.get("critical_gaps"):
                print(f"  Critical Gaps: {item['critical_gaps']}")
            if item.get("referral_message"):
                print(f"  Referral Message: \"{item['referral_message']}\"")
    else:
        print("  No jobs met the 65% approval threshold.")

    with sqlite3.connect(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT source, role, company, ai_status, ai_score, ai_remark FROM raw_job_hunt WHERE ai_status IS NOT NULL ORDER BY ai_evaluated_at DESC;"
        )
        evaluated_all = cursor.fetchall()

    print(f"\nALL EVALUATED JOBS AUDIT LIST ({len(evaluated_all)} Total in DB):")
    for idx, (source_val, role_name, comp, status, score, remark) in enumerate(evaluated_all, 1):
        score_label = f"{score}/100" if score is not None else "N/A"
        print(f"\n  {idx}. [{source_val.upper()}] [{status}] ({score_label}) \"{role_name}\" at {comp}")
        if remark:
            print(f"     Reasoning: {remark}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Live 3-source scrape and OpenRouter AI matching test.")
    parser.add_argument("--api-key", default=os.environ.get("OPENROUTER_API_KEY", ""), help="OpenRouter API Key")
    parser.add_argument("--model", default="nvidia/nemotron-3.5-lightning:free", help="OpenRouter model")
    parser.add_argument("--role", default="SDE 1 Python", help="Job search role (default: SDE 1 Python)")
    parser.add_argument("--location", default="Bengaluru", help="Job location (default: Bengaluru)")
    parser.add_argument("--count", type=int, default=5, help="Number of jobs to scrape per source (default: 5)")
    args = parser.parse_args()

    api_key = args.api_key.strip()
    if not api_key:
        print("[!] No OpenRouter API key provided.")
        sys.exit(1)

    asyncio.run(run_live_verification(api_key, args.model, args.role, args.location, args.count))


if __name__ == "__main__":
    main()
