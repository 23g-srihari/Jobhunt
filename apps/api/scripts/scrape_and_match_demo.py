"""Live Scraping and AI Matching Demo Script.

Searches 10 jobs per source (LinkedIn, Indeed, Naukri) for Python Developer
and SDE 1 in Bengaluru, then evaluates each job live through DeepSeek with Gate 0.
"""

from __future__ import annotations

import asyncio
import os

from jobhunt_api.config import resolve_data_dir, resolve_db_path
from jobhunt_api.modules.collection.contracts import JobSearchRequest
from jobhunt_api.modules.collection.runners.runner import build_default_smoke_runner
from jobhunt_api.modules.collection.storage import JobHuntRepository
from jobhunt_api.modules.matching import MatchingSettingsManager
from jobhunt_api.modules.matching.adapters.openrouter import OpenRouterEvaluator
from jobhunt_api.modules.matching.contracts import JobMatchTarget
from jobhunt_api.modules.matching.persistence import save_match_evaluation
from jobhunt_api.modules.matching.settings_models import (
    DEFAULT_FALLBACK_MODEL,
    MatchingSettingsUpdate,
)
from jobhunt_api.modules.resumes import ResumeDetail, ResumeStorageManager

MOCK_RESUME = """# Aarav Sharma
**Role**: Software Development Engineer 1 (SDE 1) - Python & AI / RAG Systems
**Experience**: 1.0 Year | Location: Bengaluru, India

## Summary
SDE 1 with 1 year of production experience specializing in Python backend
development with FastAPI and end-to-end Retrieval-Augmented Generation (RAG)
pipelines using LangChain, LlamaIndex, and ChromaDB.

## Skills
- Python, FastAPI, Pydantic, AsyncIO, SQLAlchemy
- LangChain, LlamaIndex, ChromaDB, pgvector, BM25 Hybrid Retrieval
- PostgreSQL, SQLite, Redis, Docker, Git, Pytest

## Work Experience
### SDE 1 - Backend & AI Pipelines | NexusAI Technologies, Bengaluru
*July 2023 - Present (1.0 Year)*
- Built high-performance async REST APIs using FastAPI and Python AsyncIO.
- Designed end-to-end RAG pipelines with LlamaIndex and ChromaDB (92% accuracy).
- Implemented hybrid dense + BM25 keyword retrieval with cross-encoder re-ranking.
- Integrated Redis semantic caching to optimize latency and LLM costs.

## Education
B.Tech in Computer Science & Engineering (2023) | CGPA: 8.7/10.0
"""


def banner(text: str) -> None:
    sep = "=" * 75
    print(f"\n{sep}\n  {text}\n{sep}")


async def evaluate_pending_jobs(
    evaluator: OpenRouterEvaluator,
    pending: list[dict[str, object]],
    resume_detail: ResumeDetail,
    repo: JobHuntRepository,
) -> tuple[int, int, int]:
    evaluated = 0
    approved = 0
    rejected = 0

    for idx, raw_job in enumerate(pending, 1):
        target = JobMatchTarget(
            job_id=str(raw_job["job_id"]),
            role=str(raw_job["role"]),
            company=str(raw_job.get("company") or "Unknown"),
            location=str(raw_job.get("location") or ""),
            description=str(raw_job.get("description") or ""),
            is_remote=bool(raw_job.get("is_remote", False)),
            date_posted=(
                str(raw_job["date_posted"])
                if raw_job.get("date_posted")
                else None
            ),
        )

        print(f"\n[{idx}/{len(pending)}] Evaluating: {target.company} - {target.role}")
        try:
            result = await evaluator.evaluate_job(target, [resume_detail])
            evaluation = result.evaluations[0]
            score = result.highest_score
            exp_verdict = evaluation.experience_verdict.value
            verdict = save_match_evaluation(repo, target.job_id, result, threshold=70)
            evaluated += 1

            if verdict == "APPROVED":
                approved += 1
                tag = "[ACCEPTED]"
            else:
                rejected += 1
                tag = "[REJECTED]"

            print(f"  {tag} Final Score: {score}/100 | Experience: {exp_verdict}")
            print(f"  Gate 0 / Match Summary: {result.key_match_summary}")
            if evaluation.reasoning:
                first_reason = evaluation.reasoning.strip().split("\n")[0]
                print(f"  Reasoning:              {first_reason}")
        except Exception as exc:
            print(f"  [ERROR] Evaluation failed: {exc}")

    return evaluated, approved, rejected


def main() -> None:
    data_dir = resolve_data_dir()
    db_path = resolve_db_path(data_dir)
    print(f"Data Dir: {data_dir.resolve()}")
    print(f"Database: {db_path.resolve()}")

    repo = JobHuntRepository(db_path)
    resumes_dir = data_dir / "resumes"
    resumes_mgr = ResumeStorageManager(db_path=db_path, storage_dir=resumes_dir)
    settings_mgr = MatchingSettingsManager(data_dir / "matching_settings.json")

    # Step 1: Ensure Resume Slot 1 is saved
    banner("1. Candidate Resume (Slot 1)")
    resume = resumes_mgr.save_resume(
        slot=1,
        custom_name="SDE 1 - Python AI RAG",
        raw_markdown=MOCK_RESUME,
        years_of_experience=1.0,
    )
    print(f"  Slot:       {resume.slot}")
    print(f"  Name:       {resume.custom_name}")
    print(f"  Experience: {resume.years_of_experience} Year(s)")
    print(f"  Length:     {resume.char_count} characters")

    # Step 2: OpenRouter API Configuration
    banner("2. AI Model & API Key Configuration")
    api_key = (
        os.environ.get("OPENROUTER_API_KEY", "").strip()
        or settings_mgr.get_settings().openrouter_api_key
    )
    if not api_key:
        print("  [ERROR] No OpenRouter API key found!")
        print("  Please set $env:OPENROUTER_API_KEY or save it in settings.")
        return

    settings_mgr.update_settings(
        MatchingSettingsUpdate(
            openrouter_api_key=api_key,
            selected_model="deepseek/deepseek-chat",
            fallback_model=DEFAULT_FALLBACK_MODEL,
            manual_free_only=False,
            concurrency=3,
            match_threshold=70,
        )
    )
    curr_settings = settings_mgr.get_settings()
    masked = (
        curr_settings.openrouter_api_key[:8]
        + "..."
        + curr_settings.openrouter_api_key[-4:]
    )
    print(f"  Model:     {curr_settings.selected_model}")
    print(f"  Threshold: {curr_settings.match_threshold}%")
    print(f"  Key:       {masked}")

    # Step 3: Live Scrape across 3 sources
    banner("3. Live Scraping (10 Jobs/Source from LinkedIn, Indeed, Naukri)")
    roles_to_scrape = ["Python Developer", "SDE 1"]
    location = "Bengaluru"
    runner = build_default_smoke_runner()

    all_scraped_jobs = []
    for role in roles_to_scrape:
        print(f"\n--> Scraping up to 10 jobs for '{role}' in {location}...")
        req = JobSearchRequest(
            role=role,
            location=location,
            hours_old=360,
            results_wanted=10,
            fetch_descriptions=True,
            country_code="india",
        )
        report = runner.run(req)
        print(f"    Elapsed: {report.elapsed_seconds:.2f}s")
        for src_rep in report.source_reports:
            s_name = src_rep.source.value.upper()
            print(
                f"    [{s_name}] Status: {src_rep.status.value} | "
                f"Jobs Found: {src_rep.result_count}"
            )
            for err in src_rep.errors:
                print(f"      Notice: {err.category.value} - {err.message}")
            for job in src_rep.jobs:
                all_scraped_jobs.append(job)
                desc_len = len(job.description or "")
                print(f"      * [{job.company}] {job.role} (desc: {desc_len} chars)")

    banner("4. Persisting Jobs to SQLite")
    if all_scraped_jobs:
        saved = repo.save_jobs(tuple(all_scraped_jobs))
        print(f"  Saved {saved} job postings into SQLite (raw_job_hunt table).")
    else:
        print("  No new jobs scraped in this round.")

    # Step 5: AI Evaluation with Gate 0
    banner("5. Live AI Matching with Gate 0 (Direct Employer Authenticity Check)")
    pending = repo.get_pending_ai_jobs(limit=15)
    print(f"  Found {len(pending)} enriched job(s) ready for AI evaluation.\n")

    evaluator = OpenRouterEvaluator(
        api_key=curr_settings.openrouter_api_key,
        selected_model=curr_settings.selected_model,
        fallback_model=curr_settings.fallback_model,
    )

    resume_detail = resumes_mgr.get_resume(1)
    if not resume_detail:
        print("  [ERROR] Resume Slot 1 not found.")
        return

    evaluated_count, approved_count, rejected_count = asyncio.run(
        evaluate_pending_jobs(evaluator, pending, resume_detail, repo)
    )

    # Step 6: Final Summary
    banner("6. Run Summary & Dashboard Verification")
    print(f"  Total Jobs Evaluated: {evaluated_count}")
    print(f"  Approved (>= 70%):    {approved_count}")
    print(f"  Rejected:             {rejected_count}")

    approved_in_db = repo.get_approved_jobs(limit=20)
    print(f"\n  Jobs in 'ai_approved_jobs' (Desktop App Feed): {len(approved_in_db)}")
    for a in approved_in_db:
        score_val = a.get("match_score") or a.get("ai_score")
        link = a.get("job_link")
        print(f"    * {a['company']} - {a['role']} ({score_val}/100) -> {link}")


if __name__ == "__main__":
    main()