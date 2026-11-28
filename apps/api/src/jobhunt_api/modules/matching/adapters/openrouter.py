"""OpenRouter API client adapter for AI job-to-resume matching."""

import contextlib
from collections.abc import Callable, Sequence
from typing import NoReturn

import httpx

from ...resumes import ResumeDetail
from ..budget import PaidSpendGuard
from ..contracts import JobMatchEvaluationResult, JobMatchTarget
from ..evaluator import JobMatchEvaluator
from ..prompt import build_split_matching_prompt, parse_llm_matching_response
from .openrouter_free import FreePoolContext, try_free_pool_with_backoff
from .openrouter_protocol import (
    OPENROUTER_AUTH_KEY_URL,
    OPENROUTER_COMPLETIONS_URL,
    OpenRouterAuthenticationError,
    OpenRouterCompletionResult,
    OpenRouterConfigurationError,
    OpenRouterCreditExhaustedError,
    OpenRouterDailyLimitError,
    OpenRouterError,
    OpenRouterFatalError,
    OpenRouterModelUnavailableError,
    OpenRouterTransientError,
    build_default_http_client,
    compute_backoff_sleep,
    is_free_model,
    verify_openrouter_api_key,
)
from .openrouter_routing import (
    DEFAULT_FREE_MODEL_POOL,
    FREE_DEFAULT_JITTER_SECONDS,
    FreeTierRateLimiter,
    HybridModelRouter,
    build_free_model_pool,
)
from .openrouter_transport import OpenRouterTransport

LogEmitter = Callable[[str, str], None]
UsageRecorder = Callable[..., None]

__all__ = [
    "OPENROUTER_AUTH_KEY_URL",
    "OPENROUTER_COMPLETIONS_URL",
    "OpenRouterAuthenticationError",
    "OpenRouterConfigurationError",
    "OpenRouterCreditExhaustedError",
    "OpenRouterDailyLimitError",
    "OpenRouterError",
    "OpenRouterEvaluator",
    "OpenRouterFatalError",
    "OpenRouterModelUnavailableError",
    "OpenRouterTransientError",
]


class OpenRouterEvaluator(JobMatchEvaluator):
    """Evaluates job targets against resumes via OpenRouter with adaptive resilience."""

    def __init__(
        self,
        api_key: str,
        selected_model: str = "deepseek/deepseek-chat",
        fallback_model: str = "openrouter/free",
        client: httpx.AsyncClient | None = None,
        log_emitter: LogEmitter | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._selected_model = selected_model.strip()
        self._fallback_model = fallback_model.strip()
        self._log_emitter = log_emitter
        self._usage_recorder: UsageRecorder | None = None
        self._hybrid_router: HybridModelRouter | None = None
        self._spend_guard: PaidSpendGuard | None = None
        self._free_only_pool: tuple[str, ...] = DEFAULT_FREE_MODEL_POOL
        self._free_only_router: HybridModelRouter | None = None
        self._free_limiter = FreeTierRateLimiter(
            jitter_seconds=FREE_DEFAULT_JITTER_SECONDS
        )
        self._last_logged_model = ""
        self._client = client or build_default_http_client()
        self._owns_client = client is None
        self._transport = OpenRouterTransport(
            self._client,
            self._api_key,
            self._selected_model,
            self._free_limiter,
            self._log_emitter,
        )
        self._transport.set_backoff_fn(self._calculate_backoff_sleep)

    def attach_usage_recorder(self, recorder: UsageRecorder) -> None:
        """Register a callback receiving token counts, cost, and cache hits."""
        self._usage_recorder = recorder
        self._transport.set_usage_recorder(recorder)

    def attach_hybrid_router(
        self,
        router: HybridModelRouter | None,
        *,
        rate_limiter: FreeTierRateLimiter | None = None,
    ) -> None:
        """Attach optional Hybrid Free/Paid router and custom 20-RPM pacer."""
        self._hybrid_router = router
        if rate_limiter is not None:
            self._free_limiter = rate_limiter
            self._transport.set_rate_limiter(rate_limiter)

    def attach_spend_guard(
        self,
        guard: PaidSpendGuard | None,
        *,
        free_models: Sequence[str] = (),
    ) -> None:
        """Attach paid-spend cap guard and live free fallback pool."""
        self._spend_guard = guard
        self._transport.set_spend_guard(guard)
        pref = (
            self._selected_model
            if is_free_model(self._selected_model)
            else self._fallback_model
        )
        self._free_only_pool = build_free_model_pool(
            preferred_free_model=pref, live_free_models=free_models
        )
        self._free_only_router = None

    async def evaluate_job(
        self, target: JobMatchTarget, resumes: Sequence[ResumeDetail]
    ) -> JobMatchEvaluationResult:
        """Evaluate single job honoring spend cap, manual free-only, or direct mode."""
        if not self._api_key:
            raise OpenRouterConfigurationError(
                "OpenRouter API key is not configured. Please save your key "
                "in Settings."
            )

        static_prefix, dynamic_suffix = build_split_matching_prompt(target, resumes)
        free_only = self._is_free_only_locked()
        if free_only:
            self._log_spend_lock_if_needed()

        if self._hybrid_router is not None:
            return await self._evaluate_hybrid(
                target, static_prefix, dynamic_suffix, free_only=free_only
            )
        if free_only:
            return await self._evaluate_free_only(static_prefix, dynamic_suffix)
        return await self._evaluate_single_model(
            self._selected_model, target.job_id, static_prefix, dynamic_suffix
        )

    def _is_free_only_locked(self) -> bool:
        return self._spend_guard is not None and self._spend_guard.is_free_only_locked()

    def _log_spend_lock_if_needed(self) -> None:
        if self._spend_guard is None:
            return
        if self._spend_guard.consume_lock_warning() is not None:
            model = "" if self._hybrid_router is not None else self._selected_model
            self._emit_log("WARNING", self._spend_guard.format_lock_message(model))

    def _raise_spend_locked(self) -> NoReturn:
        self._log_spend_lock_if_needed()
        assert self._spend_guard is not None
        raise OpenRouterDailyLimitError(self._spend_guard.format_exhausted_error())

    def _set_last_logged_model(self, model: str) -> None:
        self._last_logged_model = model

    def _build_eval_result(
        self, completion: OpenRouterCompletionResult, fallback_model: str
    ) -> JobMatchEvaluationResult:
        parsed = parse_llm_matching_response(completion.content)
        return parsed.model_copy(
            update={
                "model_used": completion.model_used or fallback_model,
                "cached_tokens": completion.cached_tokens,
            }
        )

    def _get_free_only_router(self) -> HybridModelRouter:
        if self._free_only_router is None:
            self._free_only_router = HybridModelRouter(
                paid_model="", free_models=self._free_only_pool
            )
        return self._free_only_router

    async def _try_free_pool(
        self,
        router: HybridModelRouter,
        candidates: Sequence[str],
        static_prefix: str,
        dynamic_suffix: str,
        *,
        is_probe: bool,
    ) -> JobMatchEvaluationResult | None:
        ctx = FreePoolContext(
            transport=self._transport,
            rate_limiter=self._free_limiter,
            emit_log=self._emit_log,
            is_free_locked=self._is_free_only_locked,
            raise_locked=self._raise_spend_locked,
            set_last_model=self._set_last_logged_model,
            build_result=self._build_eval_result,
            last_model=self._last_logged_model,
        )
        return await try_free_pool_with_backoff(
            ctx, router, candidates, (static_prefix, dynamic_suffix), is_probe=is_probe
        )

    async def _evaluate_free_only(
        self, static_prefix: str, dynamic_suffix: str
    ) -> JobMatchEvaluationResult:
        router = self._get_free_only_router()
        _, candidates, _ = router.plan_attempts(free_only=True)
        result = await self._try_free_pool(
            router, candidates, static_prefix, dynamic_suffix, is_probe=False
        )
        if result is not None:
            return result
        self._raise_spend_locked()

    async def _evaluate_hybrid(
        self,
        target: JobMatchTarget,
        static_prefix: str,
        dynamic_suffix: str,
        *,
        free_only: bool = False,
    ) -> JobMatchEvaluationResult:
        assert self._hybrid_router is not None
        tier_mode, candidates, is_probe = self._hybrid_router.plan_attempts(
            free_only=free_only
        )
        try:
            if tier_mode in ("FREE", "FREE_PROBE"):
                result = await self._try_free_pool(
                    self._hybrid_router,
                    candidates,
                    static_prefix,
                    dynamic_suffix,
                    is_probe=is_probe,
                )
                if result is not None:
                    return result
            if free_only or self._is_free_only_locked():
                self._raise_spend_locked()
            paid_model = self._hybrid_router.paid_model or self._selected_model
            return await self._evaluate_single_model(
                paid_model, target.job_id, static_prefix, dynamic_suffix
            )
        finally:
            if is_probe:
                self._hybrid_router.release_probe()

    async def _evaluate_single_model(
        self, model: str, job_id: str, static_prefix: str, dynamic_suffix: str
    ) -> JobMatchEvaluationResult:
        try:
            completion = await self._transport.dispatch_with_retry(
                model, static_prefix, dynamic_suffix
            )
            return self._build_eval_result(completion, model)
        except OpenRouterDailyLimitError:
            if self._is_free_only_locked():
                self._log_spend_lock_if_needed()
                return await self._evaluate_free_only(static_prefix, dynamic_suffix)
            raise
        except OpenRouterFatalError:
            raise
        except Exception as exc:
            raise OpenRouterModelUnavailableError(
                f"Model '{model}' failed evaluation for job {job_id}: {exc}. "
                "Halting batch gracefully."
            ) from exc

    async def test_connection(
        self, candidate_key: str | None = None
    ) -> tuple[bool, str]:
        """Test API key validity against OpenRouter auth endpoint."""
        key_to_test = candidate_key.strip() if candidate_key else self._api_key
        if not key_to_test:
            return False, "API key cannot be blank."
        return await verify_openrouter_api_key(self._client, key_to_test)

    async def close(self) -> None:
        """Close internal HTTP client if owned."""
        if self._owns_client:
            await self._client.aclose()

    def _calculate_backoff_sleep(
        self, response: httpx.Response | None, attempt: int
    ) -> float:
        return compute_backoff_sleep(attempt, response)

    def _emit_log(self, level: str, message: str) -> None:
        if self._log_emitter:
            with contextlib.suppress(Exception):
                self._log_emitter(level, message)
