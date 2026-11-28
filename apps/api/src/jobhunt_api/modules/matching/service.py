"""AI Job Matching Batch Engine with parallel dispatch and threshold filtering."""

import asyncio
import contextlib
import time
from collections.abc import Callable, Sequence
from typing import cast

from ..collection.storage.repository import JobHuntRepository
from ..resumes import ResumeDetail, ResumeStorageManager
from .adapters.openrouter import OpenRouterEvaluator
from .adapters.openrouter_routing import HybridModelRouter, build_free_model_pool
from .contracts import (
    JobMatchEvaluationResult,
    JobMatchTarget,
    MatchBatchReport,
    MatchingEngineConfig,
)
from .evaluator import EvaluationFatalError, JobMatchEvaluator
from .persistence import save_match_evaluation
from .settings import MatchingSettings, MatchingSettingsManager

LogEmitter = Callable[[str, str], None]
LiveFreeModelsProvider = Callable[[], Sequence[str]]


def _format_exc_line(exc: BaseException) -> str:
    detail = " ".join(str(exc).split())
    if len(detail) > 240:
        detail = f"{detail[:237]}..."
    if detail:
        return f"[{exc.__class__.__name__}]: {detail}"
    return f"[{exc.__class__.__name__}]"


def _report_empty() -> MatchBatchReport:
    return MatchBatchReport(
        total_processed=0,
        approved_count=0,
        rejected_count=0,
        failed_count=0,
        duration_seconds=0.0,
    )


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
        self._hybrid_router: HybridModelRouter | None = None
        self._router_signature: tuple[str, str, tuple[str, ...]] | None = None
        self._live_free_models_provider: LiveFreeModelsProvider | None = None

    @property
    def is_running(self) -> bool:
        return self._is_running

    @property
    def hybrid_router(self) -> HybridModelRouter | None:
        """Return active persistent Hybrid router if Hybrid Mode is enabled."""
        return self._hybrid_router

    def set_live_free_models_provider(self, provider: LiveFreeModelsProvider) -> None:
        """Register callable returning currently active OpenRouter :free model IDs."""
        self._live_free_models_provider = provider

    def request_stop(self) -> None:
        """Signal running batch to halt after in-flight tasks finish."""
        self._stop_requested = True

    def _record_token_usage(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float = 0.0,
        cached_tokens: int = 0,
    ) -> None:
        with contextlib.suppress(Exception):
            self._repo.record_token_usage(
                model, input_tokens, output_tokens, cost_usd, cached_tokens
            )

    def _resolve_hybrid_router(
        self, settings: MatchingSettings
    ) -> HybridModelRouter | None:
        if not settings.hybrid_mode_enabled:
            self._hybrid_router = None
            self._router_signature = None
            return None
        live_free: Sequence[str] = ()
        if self._live_free_models_provider is not None:
            with contextlib.suppress(Exception):
                live_free = self._live_free_models_provider()
        pool = build_free_model_pool(
            preferred_free_model=settings.fallback_model,
            live_free_models=live_free,
        )
        sig = (settings.selected_model, settings.fallback_model, pool)
        if self._hybrid_router is None or self._router_signature != sig:
            self._hybrid_router = HybridModelRouter(
                paid_model=settings.selected_model,
                free_models=pool,
            )
            self._router_signature = sig
        return self._hybrid_router

    def _resolve_runtime_evaluator(
        self,
    ) -> tuple[JobMatchEvaluator, int, int, str]:
        evaluator = self._evaluator
        concurrency = self._concurrency
        threshold = self._threshold
        router: HybridModelRouter | None = None
        label = ""

        if self._settings_mgr is not None:
            settings = self._settings_mgr.get_settings()
            concurrency = max(1, settings.concurrency)
            threshold = settings.match_threshold
            router = self._resolve_hybrid_router(settings)
            if evaluator is None:
                or_eval = OpenRouterEvaluator(
                    api_key=settings.openrouter_api_key or "",
                    selected_model=settings.selected_model,
                    fallback_model=settings.fallback_model,
                    log_emitter=self._log_emitter,
                )
                or_eval.attach_hybrid_router(router)
                evaluator = or_eval
            label = (
                f"hybrid(free->{settings.selected_model})"
                if settings.hybrid_mode_enabled
                else settings.selected_model
            )

        if evaluator is None:
            raise RuntimeError("No evaluator configured for matching engine.")

        attach_fn = getattr(evaluator, "attach_usage_recorder", None)
        if callable(attach_fn):
            attach_fn(self._record_token_usage)

        if not label:
            label = (
                getattr(evaluator, "_selected_model", None)
                or evaluator.__class__.__name__
            )
        return evaluator, concurrency, threshold, label

    async def run_batch(self, limit: int | None = None) -> MatchBatchReport:
        """Warm cache on Job #1, then run remaining pending jobs concurrently."""
        if self._is_running:
            raise RuntimeError("Matching batch is already running.")

        resumes = self._resume_mgr.get_all_resumes()
        if not resumes:
            self._emit_log(
                "INFO", "No active resumes configured. Skipping AI matching batch."
            )
            return _report_empty()

        pending_jobs = self._repo.get_pending_ai_jobs(limit=limit)
        if not pending_jobs:
            return _report_empty()

        evaluator, concurrency, threshold, model_label = (
            self._resolve_runtime_evaluator()
        )
        self._is_running = True
        self._stop_requested = False
        start_time = time.monotonic()

        try:
            self._emit_log(
                "INFO",
                f"Starting AI matching batch: {len(pending_jobs)} jobs "
                f"(model={model_label}, concurrency={concurrency}, "
                f"threshold={threshold}%).",
            )
            outcomes = await self._execute_jobs_with_warmup(
                pending_jobs,
                resumes,
                evaluator,
                concurrency=concurrency,
                threshold=threshold,
            )
            return self._summarize_batch(outcomes, time.monotonic() - start_time)
        finally:
            self._is_running = False

    async def _execute_jobs_with_warmup(
        self,
        pending_jobs: list[dict[str, object]],
        resumes: Sequence[ResumeDetail],
        evaluator: JobMatchEvaluator,
        *,
        concurrency: int,
        threshold: int,
    ) -> list[str]:
        outcomes: list[str] = []
        remaining_jobs = pending_jobs

        # Warm KV cache on Job #1 before spawning parallel workers
        if concurrency > 1 and len(pending_jobs) > 1 and not self._stop_requested:
            first_outcome = await self._process_single_job(
                pending_jobs[0], resumes, evaluator=evaluator, threshold=threshold
            )
            outcomes.append(first_outcome)
            remaining_jobs = pending_jobs[1:]

        if remaining_jobs and not self._stop_requested:
            semaphore = asyncio.Semaphore(concurrency)

            async def _worker(job: dict[str, object]) -> str:
                if self._stop_requested:
                    return "CANCELLED"
                async with semaphore:
                    if self._stop_requested:
                        return "CANCELLED"
                    return await self._process_single_job(
                        job, resumes, evaluator=evaluator, threshold=threshold
                    )

            tasks = [asyncio.create_task(_worker(job)) for job in remaining_jobs]
            outcomes.extend(await asyncio.gather(*tasks, return_exceptions=False))
        elif remaining_jobs:
            outcomes.extend(["CANCELLED"] * len(remaining_jobs))
        return outcomes

    def _summarize_batch(
        self, outcomes: list[str], elapsed_seconds: float
    ) -> MatchBatchReport:
        approved_count = sum(1 for o in outcomes if o == "APPROVED")
        rejected_count = sum(1 for o in outcomes if o == "REJECTED")
        failed_count = sum(1 for o in outcomes if o == "FAILED")
        cancelled_count = sum(1 for o in outcomes if o == "CANCELLED")
        duration = round(elapsed_seconds, 2)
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
        target = JobMatchTarget(
            job_id=job_id,
            role=role,
            company=company,
            location=str(job.get("location") or ""),
            description=str(job.get("description") or ""),
            is_remote=bool(job.get("is_remote", False)),
            date_posted=str(job["date_posted"]) if job.get("date_posted") else None,
        )

        try:
            result: JobMatchEvaluationResult = await evaluator.evaluate_job(
                target=target, resumes=resumes
            )
            outcome = save_match_evaluation(self._repo, job_id, result, threshold)
            if outcome == "APPROVED":
                self._emit_log(
                    "INFO",
                    f"Approved fit ({result.highest_score}%): '{role}' @ {company} "
                    f"[{job_id}] matched '{result.best_resume_name}'.",
                )
            return outcome
        except EvaluationFatalError as fatal_exc:
            self.request_stop()
            self._repo.save_ai_evaluation_result(job_id=job_id, ai_status="FAILED")
            self._emit_log(
                "ERROR",
                f"AI circuit breaker tripped on '{role}' @ {company} ({job_id}) "
                f"{_format_exc_line(fatal_exc)}. Halting batch.",
            )
            return "CANCELLED"
        except Exception as exc:
            self._repo.save_ai_evaluation_result(job_id=job_id, ai_status="FAILED")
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
