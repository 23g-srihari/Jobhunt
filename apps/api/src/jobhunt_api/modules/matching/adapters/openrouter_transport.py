"""HTTP transport, KV-cache fallback, and retry dispatch for OpenRouter requests."""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Callable

import httpx

from ..budget import FREE_ONLY_MAX_CONCURRENCY, PaidSpendGuard
from .openrouter_protocol import (
    DEFAULT_MAX_RETRIES,
    OPENROUTER_COMPLETIONS_URL,
    OpenRouterCompletionResult,
    OpenRouterDailyLimitError,
    OpenRouterFatalError,
    OpenRouterModelUnavailableError,
    OpenRouterTransientError,
    OpenRouterUnsupportedCacheError,
    build_completion_request,
    compute_backoff_sleep,
    extract_error_message,
    is_free_model,
    parse_completion_response,
    parse_retry_after,
    raise_for_error_status,
    record_usage_safely,
    safe_exc_detail,
)
from .openrouter_routing import FreeTierRateLimiter

LogEmitter = Callable[[str, str], None]
UsageRecorder = Callable[..., None]
BackoffFn = Callable[[httpx.Response | None, int], float]


class OpenRouterTransport:
    """Executes single and retried OpenRouter completion calls with spend safety."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        api_key: str,
        selected_model: str,
        free_limiter: FreeTierRateLimiter,
        log_emitter: LogEmitter | None = None,
    ) -> None:
        self._client = client
        self._api_key = api_key
        self._selected_model = selected_model
        self._free_limiter = free_limiter
        self._log_emitter = log_emitter
        self._usage_recorder: UsageRecorder | None = None
        self._spend_guard: PaidSpendGuard | None = None
        self._backoff_fn: BackoffFn = lambda resp, attempt: compute_backoff_sleep(
            attempt, resp
        )
        self._plain_text_models: set[str] = set()
        self._free_semaphore = asyncio.Semaphore(FREE_ONLY_MAX_CONCURRENCY)
        self._near_cap_lock = asyncio.Lock()

    def set_usage_recorder(self, recorder: UsageRecorder | None) -> None:
        """Attach token usage and USD cost callback."""
        self._usage_recorder = recorder

    def set_rate_limiter(self, rate_limiter: FreeTierRateLimiter) -> None:
        """Replace free-tier 20 RPM rate limiter."""
        self._free_limiter = rate_limiter

    def set_spend_guard(self, guard: PaidSpendGuard | None) -> None:
        """Attach $10 paid spend guard enforced before any paid HTTP dispatch."""
        self._spend_guard = guard

    def set_backoff_fn(self, backoff_fn: BackoffFn) -> None:
        """Override retry backoff calculator callback."""
        self._backoff_fn = backoff_fn

    @contextlib.asynccontextmanager
    async def free_slot(self) -> AsyncIterator[None]:
        """Limit concurrent :free rotation workers to 3 even on mid-batch lock."""
        async with self._free_semaphore:
            yield

    async def dispatch_with_retry(
        self, model: str, static_prefix: str, dynamic_suffix: str
    ) -> OpenRouterCompletionResult:
        """Execute completion with retries, throttling single-flight near $10 cap."""
        if is_free_model(model):
            await self._free_limiter.acquire()
        elif self._spend_guard is not None and self._spend_guard.is_free_only_locked():
            raise OpenRouterDailyLimitError(self._spend_guard.format_exhausted_error())
        return await self._run_retry_loop(model, static_prefix, dynamic_suffix)

    async def _post_guarded(
        self, model: str, static_prefix: str, dynamic_suffix: str
    ) -> OpenRouterCompletionResult:
        guard = self._spend_guard
        if is_free_model(model) or guard is None:
            return await self.post_once(model, static_prefix, dynamic_suffix)
        if guard.is_free_only_locked():
            raise OpenRouterDailyLimitError(guard.format_exhausted_error())
        if guard.is_near_cap():
            async with self._near_cap_lock:
                if guard.is_free_only_locked():
                    raise OpenRouterDailyLimitError(guard.format_exhausted_error())
                return await self.post_once(model, static_prefix, dynamic_suffix)
        return await self.post_once(model, static_prefix, dynamic_suffix)

    async def _run_retry_loop(
        self, model: str, static_prefix: str, dynamic_suffix: str
    ) -> OpenRouterCompletionResult:
        last_error: Exception | None = None
        for attempt in range(1, DEFAULT_MAX_RETRIES + 1):
            try:
                return await self._post_guarded(model, static_prefix, dynamic_suffix)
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
                    else self._backoff_fn(None, attempt)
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
                delay = self._backoff_fn(None, attempt)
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

    async def post_once(
        self, model: str, static_prefix: str, dynamic_suffix: str
    ) -> OpenRouterCompletionResult:
        """Send one completion, falling back to plain text on cache rejection."""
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
    ) -> OpenRouterCompletionResult:
        if (
            not is_free_model(model)
            and self._spend_guard is not None
            and self._spend_guard.is_free_only_locked()
        ):
            raise OpenRouterDailyLimitError(self._spend_guard.format_exhausted_error())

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
            parsed = parse_completion_response(
                response, requested_model=model or self._selected_model
            )
            record_usage_safely(
                self._usage_recorder, model or self._selected_model, parsed
            )
            return parsed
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

    def _emit_log(self, level: str, message: str) -> None:
        if self._log_emitter:
            with contextlib.suppress(Exception):
                self._log_emitter(level, message)
