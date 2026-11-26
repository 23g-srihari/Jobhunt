"""AI Job Matching Batch Engine with parallel dispatch and threshold filtering."""

import asyncio
import contextlib
import json
import time
from collections.abc import Callable, Sequence
from typing import cast

from ..collection.storage.repository import ApprovedJobRecord, JobHuntRepository
from ..resumes import ResumeDetail, ResumeStorageManager
from .adapters.openrouter import OpenRouterEvaluator
from .contracts import (
    JobMatchEvaluationResult,
    JobMatchTarget,
    MatchBatchReport,
    MatchingEngineConfig,
)
from .evaluator import EvaluationFatalError, JobMatchEvaluator
from .settings import MatchingSettingsManager

LogEmitter = Callable[[str, str], None]


def _format_exc_line(exc: BaseException) -> str:
    detail = " ".join(str(exc).split())
    if len(detail) > 240:
        detail = f"{detail[:237]}..."
    if detail:
        return f"[{exc.__class__.__name__}]: {detail}"
    return f"[{exc.__class__.__name__}]"


class JobMatchingBatchEngine:
    """Orchestrates parallel AI evaluations with threshold filtering."""

    def __init__(
        self,
        repository: JobHuntRepository,
        resume_manager: ResumeStorageManager,
        evaluator: JobMatchEvaluator | None = None,
        *,
        config: MatchingEngineConfig | None = None,
        log_emitter: LogEmitter | None = None,
    ) -> None:
        self._repo = repository
        self._resume_mgr = resume_manager
        self._evaluator = evaluator
        cfg = config or MatchingEngineConfig()
        self._settings_mgr = (
            cast(MatchingSettingsManager, cfg.settings_manager)
            if cfg.settings_manager
            else None
        )
        self._concurrency = max(1, cfg.concurrency)
        self._threshold = cfg.match_threshold
        self._log_emitter = log_emitter
        self._stop_requested = False
        self._is_running = False

    @property
    def is_running(self) -> bool:
        return self._is_running

    def request_stop(self) -> None:
        """Signal running batch to halt after in-flight tasks finish."""
        self._stop_requested = True

    async def run_batch(self, limit: int | None = None) -> MatchBatchReport:
        """Fetch pending enriched jobs and evaluate in parallel batches."""
        if self._is_running:
            raise RuntimeError("Matching batch is already running.")

        resumes = self._resume_mgr.get_all_resumes()
        if not resumes:
            self._emit_log(
                "INFO",
                "No active resumes configured. Skipping AI matching batch.",
            )
            return MatchBatchReport(
                total_processed=0,
                approved_count=0,
                rejected_count=0,
                failed_count=0,
                duration_seconds=0.0,
            )

        pending_jobs = self._repo.get_pending_ai_jobs(limit=limit)
        if not pending_jobs:
            return MatchBatchReport(
                total_processed=0,
                approved_count=0,
                rejected_count=0,
                failed_count=0,
                duration_seconds=0.0,
            )

        evaluator = self._evaluator
        concurrency = self._concurrency
        threshold = self._threshold
        if self._settings_mgr is not None:
            settings = self._settings_mgr.get_settings()
            concurrency = max(1, settings.concurrency)
            threshold = settings.match_threshold
            if evaluator is None:
                evaluator = OpenRouterEvaluator(
                    api_key=settings.openrouter_api_key or "",
                    selected_model=settings.selected_model,
                    log_emitter=self._log_emitter,
                )

        if evaluator is None:
            raise RuntimeError("No evaluator configured for matching engine.")

        model_label = (
            getattr(evaluator, "_selected_model", None) or evaluator.__class__.__name__
        )
        self._is_running = True
        self._stop_requested = False
        start_time = time.monotonic()
        semaphore = asyncio.Semaphore(concurrency)

        approved_count = 0
        rejected_count = 0
        failed_count = 0
        cancelled_count = 0

        async def _worker(job: dict[str, object]) -> str:
            if self._stop_requested:
                return "CANCELLED"
            async with semaphore:
                if self._stop_requested:
                    return "CANCELLED"
                return await self._process_single_job(
                    job, resumes, evaluator=evaluator, threshold=threshold
                )

        try:
            self._emit_log(
                "INFO",
                f"Starting AI matching batch: {len(pending_jobs)} jobs "
                f"(model={model_label}, concurrency={concurrency}, "
                f"threshold={threshold}%).",
            )
            tasks = [asyncio.create_task(_worker(job)) for job in pending_jobs]
            results = await asyncio.gather(*tasks, return_exceptions=False)

            for outcome in results:
                if outcome == "APPROVED":
                    approved_count += 1
                elif outcome == "REJECTED":
                    rejected_count += 1
                elif outcome == "FAILED":
                    failed_count += 1
                elif outcome == "CANCELLED":
                    cancelled_count += 1

            duration = round(time.monotonic() - start_time, 2)
            processed = approved_count + rejected_count + failed_count
            cancel_note = f", {cancelled_count} cancelled" if cancelled_count else ""
            lvl = "WARNING" if failed_count > 0 or cancelled_count > 0 else "INFO"
            self._emit_log(
                lvl,
                f"AI matching finished in {duration}s: {processed} evaluated "
                f"({approved_count} approved, {rejected_count} rejected, "
                f"{failed_count} failed{cancel_note}).",
            )
            return MatchBatchReport(
                total_processed=processed,
                approved_count=approved_count,
                rejected_count=rejected_count,
                failed_count=failed_count,
                duration_seconds=duration,
            )
        finally:
            self._is_running = False

    async def _process_single_job(
        self,
        job: dict[str, object],
        resumes: Sequence[ResumeDetail],
        *,
        evaluator: JobMatchEvaluator,
        threshold: int,
    ) -> str:
        job_id = str(job["job_id"])
        role = str(job["role"])
        company = str(job.get("company") or "Unknown")
        location = str(job.get("location") or "")
        desc = str(job.get("description") or "")
        is_remote = bool(job.get("is_remote", False))
        date_posted = str(job["date_posted"]) if job.get("date_posted") else None

        target = JobMatchTarget(
            job_id=job_id,
            role=role,
            company=company,
            location=location,
            description=desc,
            is_remote=is_remote,
            date_posted=date_posted,
        )

        try:
            result: JobMatchEvaluationResult = await evaluator.evaluate_job(
                target=target,
                resumes=resumes,
            )

            scores_json = json.dumps([e.model_dump() for e in result.evaluations])
            top_skills_json = json.dumps(result.top_matching_skills)
            critical_gaps_json = json.dumps(result.critical_gaps)
            rounds_json = json.dumps([r.model_dump() for r in result.interview_rounds])
            topics_json = json.dumps(result.interview_prep_topics)

            if result.highest_score >= threshold:
                record = ApprovedJobRecord(
                    matched_slot=result.best_slot,
                    matched_name=result.best_resume_name,
                    score=result.highest_score,
                    rationale=result.key_match_summary,
                    all_scores_json=scores_json,
                    experience_required_range=result.experience_required_range,
                    top_matching_skills_json=top_skills_json,
                    critical_gaps_json=critical_gaps_json,
                    salary_estimate=result.salary_estimate,
                    interview_prep_topics_json=topics_json,
                    interview_rounds_json=rounds_json,
                    referral_message=result.referral_message,
                )
                self._repo.save_ai_evaluation_result(
                    job_id=job_id,
                    ai_status="APPROVED",
                    approved_record=record,
                )
                self._emit_log(
                    "INFO",
                    f"Approved fit ({result.highest_score}%): '{role}' @ {company} "
                    f"[{job_id}] matched '{result.best_resume_name}'.",
                )
                return "APPROVED"

            self._repo.save_ai_evaluation_result(
                job_id=job_id,
                ai_status="REJECTED",
                ai_score=result.highest_score,
                ai_remark=result.key_match_summary,
            )
            return "REJECTED"

        except EvaluationFatalError as fatal_exc:
            self.request_stop()
            self._repo.save_ai_evaluation_result(
                job_id=job_id,
                ai_status="FAILED",
            )
            self._emit_log(
                "ERROR",
                f"AI circuit breaker tripped on '{role}' @ {company} ({job_id}) "
                f"{_format_exc_line(fatal_exc)}. Halting batch.",
            )
            return "CANCELLED"
        except Exception as exc:
            self._repo.save_ai_evaluation_result(
                job_id=job_id,
                ai_status="FAILED",
            )
            self._emit_log(
                "ERROR",
                f"AI evaluation error on '{role}' @ {company} ({job_id}) "
                f"{_format_exc_line(exc)}",
            )
            return "FAILED"

    def _emit_log(self, level: str, message: str) -> None:
        normalized = "WARNING" if level.upper() == "WARN" else level.upper()
        if self._log_emitter is not None:
            with contextlib.suppress(Exception):
                self._log_emitter(normalized, message)
            return
        self._repo.save_log(level=normalized, source="AI_MATCHER", message=message)
