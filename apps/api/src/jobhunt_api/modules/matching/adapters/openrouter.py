"""OpenRouter API client adapter for AI job-to-resume matching."""

import asyncio
import contextlib
import random
from collections.abc import Callable, Sequence

import httpx

from ...resumes import ResumeDetail
from ..contracts import JobMatchEvaluationResult, JobMatchTarget
from ..evaluator import JobMatchEvaluator
from ..prompt import build_split_matching_prompt, parse_llm_matching_response
from .openrouter_protocol import (
    DEFAULT_CONNECT_TIMEOUT_SECONDS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_READ_TIMEOUT_SECONDS,
    MAX_RETRY_AFTER_CAP_SECONDS,
    OPENROUTER_AUTH_KEY_URL,
    OPENROUTER_COMPLETIONS_URL,
    RETRY_BACKOFF_LADDER,
    OpenRouterAuthenticationError,
    OpenRouterConfigurationError,
    OpenRouterCreditExhaustedError,
    OpenRouterDailyLimitError,
    OpenRouterError,
    OpenRouterFatalError,
    OpenRouterModelUnavailableError,
    OpenRouterTransientError,
    OpenRouterUnsupportedCacheError,
    build_completion_request,
    extract_error_message,
    is_free_model,
    parse_completion_response,
    parse_retry_after,
    raise_for_error_status,
    record_usage_safely,
    safe_exc_detail,
    verify_openrouter_api_key,
)
from .openrouter_routing import FreeTierRateLimiter, HybridModelRouter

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
        fallback_model: str = "meta-llama/llama-3.3-70b-instruct:free",
        client: httpx.AsyncClient | None = None,
        log_emitter: LogEmitter | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._selected_model = selected_model.strip()
        self._fallback_model = fallback_model.strip()
        self._log_emitter = log_emitter
        self._usage_recorder: UsageRecorder | None = None
        self._hybrid_router: HybridModelRouter | None = None
        self._free_limiter = FreeTierRateLimiter()
        self._plain_text_models: set[str] = set()
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=DEFAULT_CONNECT_TIMEOUT_SECONDS,
                read=DEFAULT_READ_TIMEOUT_SECONDS,
                write=DEFAULT_CONNECT_TIMEOUT_SECONDS,
                pool=DEFAULT_CONNECT_TIMEOUT_SECONDS,
            ),
            limits=httpx.Limits(
                max_connections=20,
                max_keepalive_connections=10,
                keepalive_expiry=30.0,
            ),
        )
        self._owns_client = client is None

    def attach_usage_recorder(self, recorder: UsageRecorder) -> None:
        """Register a callback receiving token counts, cost, and cache hits."""
        self._usage_recorder = recorder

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

    async def evaluate_job(
        self,
        target: JobMatchTarget,
        resumes: Sequence[ResumeDetail],
    ) -> JobMatchEvaluationResult:
        """Evaluate single job target via single model or Hybrid Free/Paid router."""
        if not self._api_key:
            raise OpenRouterConfigurationError(
                "OpenRouter API key is not configured. Please save your key "
                "in Settings."
            )

        static_prefix, dynamic_suffix = build_split_matching_prompt(target, resumes)
        if self._hybrid_router is not None:
            return await self._evaluate_hybrid(target, static_prefix, dynamic_suffix)
        return await self._evaluate_single_model(
            self._selected_model, target.job_id, static_prefix, dynamic_suffix
        )

    async def _evaluate_hybrid(
        self,
        target: JobMatchTarget,
        static_prefix: str,
        dynamic_suffix: str,
    ) -> JobMatchEvaluationResult:
        assert self._hybrid_router is not None
        tier_mode, candidates, is_probe = self._hybrid_router.plan_attempts()
        try:
            if tier_mode in ("FREE", "FREE_PROBE"):
                result = await self._try_free_pool(
                    candidates, static_prefix, dynamic_suffix, is_probe=is_probe
                )
                if result is not None:
                    return result
            paid_model = self._hybrid_router.paid_model or self._selected_model
            return await self._evaluate_single_model(
                paid_model, target.job_id, static_prefix, dynamic_suffix
            )
        finally:
            if is_probe:
                self._hybrid_router.release_probe()

    async def _try_free_pool(
        self,
        candidates: Sequence[str],
        static_prefix: str,
        dynamic_suffix: str,
        *,
        is_probe: bool,
    ) -> JobMatchEvaluationResult | None:
        assert self._hybrid_router is not None
        for model in candidates:
            await self._free_limiter.acquire()
            try:
                raw = await self._post_once(model, static_prefix, dynamic_suffix)
                parsed = parse_llm_matching_response(raw)
                if self._hybrid_router.mark_free_success(model, was_probe=is_probe):
                    self._emit_log(
                        "INFO",
                        f"Free model '{model}' recovered; routing back to Free pool.",
                    )
                return parsed
            except OpenRouterAuthenticationError, OpenRouterCreditExhaustedError:
                raise
            except OpenRouterDailyLimitError as exc:
                utc_day = self._hybrid_router.mark_daily_limit_exhausted()
                self._emit_log(
                    "WARNING",
                    f"OpenRouter daily :free quota reached ({utc_day} UTC): {exc}. "
                    f"Switching to Paid model '{self._hybrid_router.paid_model}'.",
                )
                return None
            except (OpenRouterError, ValueError, httpx.HTTPError) as exc:
                self._hybrid_router.mark_free_model_failed(model)
                self._emit_log(
                    "WARNING",
                    f"Free model '{model}' failed ({safe_exc_detail(exc)}); rotating.",
                )

        cooldown = self._hybrid_router.mark_free_pool_congested(is_probe=is_probe)
        mins = max(1, int(cooldown // 60))
        self._emit_log(
            "WARNING",
            f"All {len(candidates)} free models unavailable/429; using Paid model "
            f"'{self._hybrid_router.paid_model}' for {mins}m before next probe.",
        )
        return None

    async def _evaluate_single_model(
        self,
        model: str,
        job_id: str,
        static_prefix: str,
        dynamic_suffix: str,
    ) -> JobMatchEvaluationResult:
        try:
            raw_text = await self._dispatch_with_retry(
                model, static_prefix, dynamic_suffix
            )
            return parse_llm_matching_response(raw_text)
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

    async def _dispatch_with_retry(
        self, model: str, static_prefix: str, dynamic_suffix: str
    ) -> str:
        if is_free_model(model):
            await self._free_limiter.acquire()
        last_error: Exception | None = None
        for attempt in range(1, DEFAULT_MAX_RETRIES + 1):
            try:
                return await self._post_once(model, static_prefix, dynamic_suffix)
            except OpenRouterFatalError:
                raise
            except OpenRouterTransientError as exc:
                last_error = exc
                if attempt == DEFAULT_MAX_RETRIES:
                    raise OpenRouterModelUnavailableError(
                        f"Model '{model}' failed after {DEFAULT_MAX_RETRIES} attempts: "
                        f"{last_error}. Please select an active model in Settings."
                    ) from exc
                delay = (
                    exc.retry_after
                    if exc.retry_after is not None
                    else self._calculate_backoff_sleep(None, attempt)
                )
                self._emit_log(
                    "WARNING",
                    f"Transient error on '{model}': {safe_exc_detail(exc)}. "
                    f"Retrying in {delay:.1f}s (attempt {attempt}/"
                    f"{DEFAULT_MAX_RETRIES}).",
                )
                await asyncio.sleep(delay)
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.NetworkError) as exc:
                last_error = exc
                if attempt == DEFAULT_MAX_RETRIES:
                    raise OpenRouterTransientError(
                        f"Network error on {model}: {exc}"
                    ) from exc
                delay = self._calculate_backoff_sleep(None, attempt)
                self._emit_log(
                    "WARNING",
                    f"Network glitch on '{model}': {safe_exc_detail(exc)}. "
                    f"Retrying in {delay:.1f}s (attempt {attempt}/"
                    f"{DEFAULT_MAX_RETRIES}).",
                )
                await asyncio.sleep(delay)
        raise OpenRouterModelUnavailableError(
            f"Retries exhausted for model '{model}': {last_error}"
        )

    async def _post_once(
        self, model: str, static_prefix: str, dynamic_suffix: str
    ) -> str:
        use_cache = not is_free_model(model) and model not in self._plain_text_models
        try:
            return await self._execute_http_post(
                model, static_prefix, dynamic_suffix, use_cache=use_cache
            )
        except OpenRouterUnsupportedCacheError:
            self._plain_text_models.add(model)
            return await self._execute_http_post(
                model, static_prefix, dynamic_suffix, use_cache=False
            )

    async def _execute_http_post(
        self, model: str, static_prefix: str, dynamic_suffix: str, *, use_cache: bool
    ) -> str:
        headers, payload = build_completion_request(
            self._api_key,
            model,
            static_prefix,
            dynamic_suffix,
            use_cache_control=use_cache,
        )
        response = await self._client.post(
            OPENROUTER_COMPLETIONS_URL, headers=headers, json=payload
        )
        if response.status_code == 200:
            parsed = parse_completion_response(response)
            record_usage_safely(
                self._usage_recorder, model or self._selected_model, parsed
            )
            return parsed.content
        err = extract_error_message(response)
        retry_after = parse_retry_after(response.headers.get("Retry-After"))
        raise_for_error_status(
            response.status_code,
            model,
            err,
            used_cache=use_cache,
            retry_after=retry_after,
        )
        raise OpenRouterTransientError(err, retry_after=retry_after)

    def _calculate_backoff_sleep(
        self, response: httpx.Response | None, attempt: int
    ) -> float:
        """Extract Retry-After header or calculate stepped backoff with jitter."""
        if response is not None:
            retry_after = parse_retry_after(response.headers.get("Retry-After"))
            if retry_after is not None:
                return min(retry_after, MAX_RETRY_AFTER_CAP_SECONDS)
        ladder_idx = min(attempt - 1, len(RETRY_BACKOFF_LADDER) - 1)
        return max(1.0, RETRY_BACKOFF_LADDER[ladder_idx] * random.uniform(0.75, 1.25))

    def _emit_log(self, level: str, message: str) -> None:
        if self._log_emitter:
            with contextlib.suppress(Exception):
                self._log_emitter(level, message)
