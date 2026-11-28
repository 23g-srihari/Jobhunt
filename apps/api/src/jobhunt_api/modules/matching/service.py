"""AI Job Matching Batch Engine with parallel dispatch and threshold filtering."""

import asyncio
import contextlib
import time
from collections.abc import Callable, Sequence
from typing import cast

from ..collection.storage.repository import JobHuntRepository
from ..resumes import ResumeDetail, ResumeStorageManager
from .adapters.openrouter import OpenRouterEvaluator
from .adapters.openrouter_routing import DEFAULT_FREE_MODEL_POOL, HybridModelRouter
from .budget import PAID_SPEND_CAP_USD, PaidSpendGuard
from .contracts import JobMatchEvaluationResult, MatchBatchReport, MatchingEngineConfig
from .evaluator import EvaluationFatalError, JobMatchEvaluator
from .persistence import (
    LiveFreeModelsProvider,
    RemoteSpendProvider,
    build_batch_report_and_log,
    build_empty_report,
    build_match_target,
    fetch_live_free_models,
    format_approved_model_tag,
    format_batch_start_log,
    format_hybrid_pool_log,
    format_runtime_model_label,
    record_eval_failure,
    resolve_free_candidate_pool,
    save_match_evaluation,
    sync_remote_spend_floor,
)
from .settings import MatchingSettings, MatchingSettingsManager

LogEmitter = Callable[[str, str], None]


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
        self._stop_requested, self._is_running = False, False
        self._hybrid_router: HybridModelRouter | None = None
        self._router_signature: tuple[str, str, tuple[str, ...]] | None = None
        self._live_free_models_provider: LiveFreeModelsProvider | None = None
        self._remote_spend_provider: RemoteSpendProvider | None = None
        self._resolved_live_free: tuple[str, ...] = ()
        self._batch_model_stats: dict[str, list[int]] = {}
        self._spend_guard = PaidSpendGuard(
            self._read_local_spend_usd,
            cap_usd=self._read_spend_cap_usd,
            baseline_fn=self._read_spend_baselines,
            manual_lock_fn=self._read_manual_free_only,
            observed_remote_fn=self._read_observed_remote_usd,
        )

    @property
    def is_running(self) -> bool:
        return self._is_running

    @property
    def hybrid_router(self) -> HybridModelRouter | None:
        """Return active persistent Hybrid router if Hybrid Mode is enabled."""
        return self._hybrid_router

    @property
    def spend_guard(self) -> PaidSpendGuard:
        """Return hard paid-spend guard enforcing free-only lock."""
        return self._spend_guard

    def set_live_free_models_provider(self, provider: LiveFreeModelsProvider) -> None:
        """Register sync or async provider returning live OpenRouter :free IDs."""
        self._live_free_models_provider = provider

    def set_remote_spend_provider(self, provider: RemoteSpendProvider) -> None:
        """Register sync or async provider fetching remote OpenRouter USD spend."""
        self._remote_spend_provider = provider

    def request_stop(self) -> None:
        """Signal running batch to halt after in-flight tasks finish."""
        self._stop_requested = True

    def _get_settings_or_none(self) -> MatchingSettings | None:
        if self._settings_mgr is not None:
            with contextlib.suppress(Exception):
                return self._settings_mgr.get_settings()
        return None

    def _read_local_spend_usd(self) -> float:
        with contextlib.suppress(Exception):
            return float(self._repo.get_token_usage().all_time.cost_usd)
        return 0.0

    def _read_spend_cap_usd(self) -> float:
        s = self._get_settings_or_none()
        return float(s.paid_spend_cap_usd) if s is not None else PAID_SPEND_CAP_USD

    def _read_spend_baselines(self) -> tuple[float, float]:
        s = self._get_settings_or_none()
        if s is None:
            return (0.0, 0.0)
        return float(s.spend_baseline_usd), float(s.remote_spend_baseline_usd)

    def _read_manual_free_only(self) -> bool:
        s = self._get_settings_or_none()
        return bool(s.manual_free_only) if s is not None else False

    def _read_observed_remote_usd(self) -> float:
        s = self._get_settings_or_none()
        return float(s.observed_remote_spend_usd) if s is not None else 0.0

    def _record_token_usage(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float = 0.0,
        cached_tokens: int = 0,
    ) -> None:
        counts = self._batch_model_stats.setdefault(model, [0, 0])
        counts[0] += 1
        counts[1] += max(0, int(cached_tokens))
        with contextlib.suppress(Exception):
            self._repo.record_token_usage(
                model, input_tokens, output_tokens, cost_usd, cached_tokens
            )

    def _resolve_hybrid_router(
        self, settings: MatchingSettings
    ) -> HybridModelRouter | None:
        if not settings.hybrid_mode_enabled:
            self._hybrid_router, self._router_signature = None, None
            return None
        pool = resolve_free_candidate_pool(
            settings.fallback_model,
            self._resolved_live_free,
            self._live_free_models_provider,
        )
        sig = (settings.selected_model, settings.fallback_model, pool)
        if self._hybrid_router is None or self._router_signature != sig:
            self._hybrid_router = HybridModelRouter(
                paid_model=settings.selected_model, free_models=pool
            )
            self._router_signature = sig
            self._emit_log(
                "INFO", format_hybrid_pool_log(pool, settings.selected_model)
            )
        return self._hybrid_router

    def _resolve_runtime_evaluator(
        self,
    ) -> tuple[JobMatchEvaluator, int, int, str, str]:
        evaluator = self._evaluator
        concurrency, threshold = self._concurrency, self._threshold
        hybrid, label = False, ""
        free_pool: tuple[str, ...] = DEFAULT_FREE_MODEL_POOL

        if self._settings_mgr is not None:
            settings = self._settings_mgr.get_settings()
            concurrency = max(1, settings.concurrency)
            threshold = settings.match_threshold
            hybrid = settings.hybrid_mode_enabled
            free_pool = resolve_free_candidate_pool(
                settings.fallback_model,
                self._resolved_live_free,
                self._live_free_models_provider,
            )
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
            label = format_runtime_model_label(settings, self._spend_guard)

        if evaluator is None:
            raise RuntimeError("No evaluator configured for matching engine.")
        if callable(usage_fn := getattr(evaluator, "attach_usage_recorder", None)):
            usage_fn(self._record_token_usage)
        if callable(spend_fn := getattr(evaluator, "attach_spend_guard", None)):
            spend_fn(self._spend_guard, free_models=free_pool)

        eff_conc, conc_note = self._spend_guard.resolve_runtime_concurrency(
            concurrency, hybrid=hybrid
        )
        if not label:
            label = (
                getattr(evaluator, "_selected_model", None)
                or evaluator.__class__.__name__
            )
        return evaluator, eff_conc, threshold, label, conc_note

    async def run_batch(self, limit: int | None = None) -> MatchBatchReport:
        """Warm cache on Job #1, then run remaining pending jobs concurrently."""
        if self._is_running:
            raise RuntimeError("Matching batch is already running.")
        resumes = self._resume_mgr.get_all_resumes()
        if not resumes:
            self._emit_log(
                "INFO", "No active resumes configured. Skipping AI matching batch."
            )
            return build_empty_report()
        pending_jobs = self._repo.get_pending_ai_jobs(limit=limit)
        if not pending_jobs:
            return build_empty_report()

        self._batch_model_stats.clear()
        await sync_remote_spend_floor(
            self._remote_spend_provider, self._settings_mgr, self._spend_guard
        )
        refreshed = await fetch_live_free_models(
            self._live_free_models_provider, self._settings_mgr, self._spend_guard
        )
        if refreshed is not None:
            self._resolved_live_free = refreshed
        evaluator, conc, threshold, label, note = self._resolve_runtime_evaluator()
        self._is_running, self._stop_requested, start_time = (
            True,
            False,
            time.monotonic(),
        )

        try:
            self._emit_log(
                "INFO",
                format_batch_start_log(len(pending_jobs), label, conc, threshold, note),
            )
            outcomes = await self._execute_jobs_with_warmup(
                pending_jobs, resumes, evaluator, concurrency=conc, threshold=threshold
            )
            elapsed = time.monotonic() - start_time
            report, lvl, msg = build_batch_report_and_log(
                outcomes, elapsed, self._batch_model_stats
            )
            self._emit_log(lvl, msg)
            return report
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

    async def _process_single_job(
        self,
        job: dict[str, object],
        resumes: Sequence[ResumeDetail],
        *,
        evaluator: JobMatchEvaluator,
        threshold: int,
    ) -> str:
        target = build_match_target(job)
        try:
            result: JobMatchEvaluationResult = await evaluator.evaluate_job(
                target=target, resumes=resumes
            )
            outcome = save_match_evaluation(
                self._repo, target.job_id, result, threshold
            )
            if outcome == "APPROVED":
                tag = format_approved_model_tag(result.model_used, result.cached_tokens)
                self._emit_log(
                    "INFO",
                    f"Approved fit ({result.highest_score}%): '{target.role}' @ "
                    f"{target.company} [{target.job_id}] "
                    f"matched '{result.best_resume_name}'{tag}.",
                )
            return outcome
        except EvaluationFatalError as fatal_exc:
            self.request_stop()
            return record_eval_failure(
                self._repo, self._emit_log, target, fatal_exc, is_fatal=True
            )
        except Exception as exc:
            return record_eval_failure(
                self._repo, self._emit_log, target, exc, is_fatal=False
            )

    def _emit_log(self, level: str, message: str) -> None:
        normalized = "WARNING" if level.upper() == "WARN" else level.upper()
        if self._log_emitter is not None:
            with contextlib.suppress(Exception):
                self._log_emitter(normalized, message)
            return
        self._repo.save_log(level=normalized, source="AI_MATCHER", message=message)
