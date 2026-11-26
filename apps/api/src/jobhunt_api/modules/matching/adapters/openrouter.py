"""OpenRouter API client adapter for AI job-to-resume matching."""

import asyncio
import contextlib
import random
import time
from collections.abc import Callable, Sequence

import httpx

from ...resumes import ResumeDetail
from ..contracts import JobMatchEvaluationResult, JobMatchTarget
from ..evaluator import EvaluationFatalError, JobMatchEvaluator
from ..prompt import (
    SYSTEM_PROMPT,
    build_matching_user_prompt,
    parse_llm_matching_response,
)

OPENROUTER_COMPLETIONS_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_AUTH_KEY_URL = "https://openrouter.ai/api/v1/auth/key"
DEFAULT_CONNECT_TIMEOUT_SECONDS = 10.0
DEFAULT_READ_TIMEOUT_SECONDS = 45.0
DEFAULT_MAX_RETRIES = 3
MAX_RETRY_AFTER_CAP_SECONDS = 30.0
RETRY_BACKOFF_LADDER = (2.0, 6.0, 15.0)
FREE_TIER_PACING_DELAY_SECONDS = 3.2
HTTP_BAD_REQUEST = 400
HTTP_UNAUTHORIZED = 401
HTTP_PAYMENT_REQUIRED = 402
HTTP_FORBIDDEN = 403
HTTP_NOT_FOUND = 404
HTTP_TOO_MANY_REQUESTS = 429

LogEmitter = Callable[[str, str], None]


def _safe_exc_detail(exc: Exception) -> str:
    detail = " ".join(str(exc).split())
    if len(detail) > 200:
        detail = f"{detail[:197]}..."
    return detail or exc.__class__.__name__


class OpenRouterError(Exception):
    """Base exception for OpenRouter operations."""


class OpenRouterFatalError(OpenRouterError, EvaluationFatalError):
    """Fatal non-transient error that trips the batch circuit breaker."""


class OpenRouterConfigurationError(OpenRouterFatalError):
    """Raised when API key or required client configuration is missing."""


class OpenRouterAuthenticationError(OpenRouterFatalError):
    """Fatal: Raised on HTTP 401/403 when API key is invalid or revoked."""


class OpenRouterCreditExhaustedError(OpenRouterFatalError):
    """Fatal: Raised on HTTP 402 when credit balance is depleted."""


class OpenRouterDailyLimitError(OpenRouterFatalError):
    """Fatal: Raised on HTTP 429 when daily free usage quota is exceeded."""


class OpenRouterModelUnavailableError(OpenRouterFatalError):
    """Fatal: Raised when model is decommissioned, not found (404), or down."""


class OpenRouterTransientError(OpenRouterError):
    """Retryable: Raised on rate limits or server blips."""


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
        self._last_free_call_timestamp: float = 0.0
        self._free_tier_lock = asyncio.Lock()

    async def evaluate_job(
        self,
        target: JobMatchTarget,
        resumes: Sequence[ResumeDetail],
    ) -> JobMatchEvaluationResult:
        """Evaluate single job target against candidate resumes with graceful stop."""
        if not self._api_key:
            raise OpenRouterConfigurationError(
                "OpenRouter API key is not configured. Please save your key "
                "in Settings."
            )

        user_prompt = build_matching_user_prompt(target, resumes)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

        try:
            raw_text = await self._dispatch_with_retry(self._selected_model, messages)
            return parse_llm_matching_response(raw_text)
        except OpenRouterFatalError:
            raise
        except Exception as exc:
            raise OpenRouterModelUnavailableError(
                f"Model '{self._selected_model}' failed evaluation for job "
                f"{target.job_id}: {exc}. Halting batch gracefully."
            ) from exc

    async def test_connection(
        self,
        candidate_key: str | None = None,
    ) -> tuple[bool, str]:
        """Test API key validity against OpenRouter auth endpoint."""
        key_to_test = candidate_key.strip() if candidate_key else self._api_key
        if not key_to_test:
            return False, "API key cannot be blank."

        headers = {
            "Authorization": f"Bearer {key_to_test}",
            "HTTP-Referer": "http://localhost:3000",
            "X-Title": "JobHunt Desktop",
        }
        try:
            response = await self._client.get(
                OPENROUTER_AUTH_KEY_URL, headers=headers, timeout=10.0
            )
            if response.status_code == 200:
                data = response.json().get("data", {})
                label = data.get("label") or "Active Key"
                limit_info = data.get("limit") or "Unlimited"
                return True, f"Connected to OpenRouter ({label}, Limit: {limit_info})."
            if response.status_code in (HTTP_UNAUTHORIZED, HTTP_FORBIDDEN):
                return False, "Invalid OpenRouter API key (HTTP 401 Unauthorized)."
            return (
                False,
                f"Connection test failed with HTTP status {response.status_code}.",
            )
        except Exception as exc:
            return False, f"Network error during connection test: {exc}"

    async def close(self) -> None:
        """Close internal HTTP client if owned."""
        if self._owns_client:
            await self._client.aclose()

    async def _dispatch_with_retry(
        self,
        model: str,
        messages: list[dict[str, str]],
    ) -> str:
        payload = {
            "model": model,
            "messages": messages,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "HTTP-Referer": "http://localhost:3000",
            "X-Title": "JobHunt Desktop",
            "Content-Type": "application/json",
        }

        if model.endswith(":free"):
            await self._enforce_free_tier_pacing()

        last_error: Exception | None = None

        for attempt in range(1, DEFAULT_MAX_RETRIES + 1):
            response: httpx.Response | None = None
            try:
                response = await self._client.post(
                    OPENROUTER_COMPLETIONS_URL,
                    headers=headers,
                    json=payload,
                )
                return self._handle_response_status(response, model)
            except OpenRouterFatalError:
                raise
            except OpenRouterTransientError as exc:
                last_error = exc
                if attempt == DEFAULT_MAX_RETRIES:
                    raise OpenRouterModelUnavailableError(
                        f"Model '{model}' failed after {DEFAULT_MAX_RETRIES} attempts: "
                        f"{last_error}. Please select an active model in Settings."
                    ) from exc
                sleep_duration = self._calculate_backoff_sleep(response, attempt)
                self._emit_log(
                    "WARNING",
                    f"Transient error on '{model}' [{exc.__class__.__name__}]: "
                    f"{_safe_exc_detail(exc)}. Retrying in {sleep_duration:.1f}s "
                    f"(attempt {attempt}/{DEFAULT_MAX_RETRIES}).",
                )
                await asyncio.sleep(sleep_duration)
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.NetworkError) as exc:
                last_error = exc
                if attempt == DEFAULT_MAX_RETRIES:
                    raise OpenRouterTransientError(
                        f"Network error on {model}: {exc}"
                    ) from exc
                idx = min(attempt - 1, len(RETRY_BACKOFF_LADDER) - 1)
                self._emit_log(
                    "WARNING",
                    f"Network glitch on '{model}' [{exc.__class__.__name__}]: "
                    f"{_safe_exc_detail(exc)}. Retrying in "
                    f"{RETRY_BACKOFF_LADDER[idx]:.1f}s "
                    f"(attempt {attempt}/{DEFAULT_MAX_RETRIES}).",
                )
                await asyncio.sleep(RETRY_BACKOFF_LADDER[idx])

        raise OpenRouterModelUnavailableError(
            f"Retries exhausted for model '{model}': {last_error}"
        )

    def _calculate_backoff_sleep(
        self, response: httpx.Response | None, attempt: int
    ) -> float:
        """Extract Retry-After header or calculate stepped backoff with jitter."""
        if response is not None:
            retry_after_str = response.headers.get("Retry-After")
            if retry_after_str:
                try:
                    val = float(retry_after_str)
                    return min(val, MAX_RETRY_AFTER_CAP_SECONDS)
                except ValueError:
                    pass

        ladder_idx = min(attempt - 1, len(RETRY_BACKOFF_LADDER) - 1)
        base = RETRY_BACKOFF_LADDER[ladder_idx]
        return max(1.0, base * random.uniform(0.75, 1.25))

    def _handle_response_status(self, response: httpx.Response, model: str) -> str:
        status = response.status_code
        if status == 200:
            return self._extract_content_from_success(response)

        error_message = self._extract_error_message(response)

        if status in (HTTP_UNAUTHORIZED, HTTP_FORBIDDEN):
            raise OpenRouterAuthenticationError(
                f"Authentication failed (HTTP {status}): {error_message}"
            )
        if status == HTTP_PAYMENT_REQUIRED:
            raise OpenRouterCreditExhaustedError(
                f"Credit balance depleted (HTTP 402): {error_message}"
            )
        if status == HTTP_NOT_FOUND or (
            status == HTTP_BAD_REQUEST and "model" in error_message.lower()
        ):
            raise OpenRouterModelUnavailableError(
                f"Model '{model}' not found or removed on OpenRouter (HTTP {status}): "
                f"{error_message}"
            )
        if status == HTTP_TOO_MANY_REQUESTS:
            if "daily limit" in error_message.lower():
                raise OpenRouterDailyLimitError(
                    f"Daily free quota exceeded (HTTP 429): {error_message}"
                )
            raise OpenRouterTransientError(
                f"Rate limit exceeded (HTTP 429) on {model}: {error_message}"
            )

        raise OpenRouterTransientError(
            f"OpenRouter error (HTTP {status}) on {model}: {error_message}"
        )

    def _extract_content_from_success(self, response: httpx.Response) -> str:
        data = response.json()
        choices = data.get("choices")
        if not choices or not isinstance(choices, list):
            raise OpenRouterTransientError(
                "Malformed OpenRouter response: missing choices."
            )
        message = choices[0].get("message", {})
        content = message.get("content")
        if not content or not str(content).strip():
            raise OpenRouterTransientError("OpenRouter returned empty message content.")
        return str(content)

    def _extract_error_message(self, response: httpx.Response) -> str:
        try:
            error_data = response.json().get("error", {})
            if isinstance(error_data, dict):
                return str(error_data.get("message") or response.text)
            return str(error_data)
        except Exception:
            return response.text

    async def _enforce_free_tier_pacing(self) -> None:
        """Enforce inter-request delay to guarantee requests stay under 20 RPM."""
        async with self._free_tier_lock:
            now = time.monotonic()
            elapsed = now - self._last_free_call_timestamp
            if elapsed < FREE_TIER_PACING_DELAY_SECONDS:
                wait_time = FREE_TIER_PACING_DELAY_SECONDS - elapsed
                await asyncio.sleep(wait_time)
            self._last_free_call_timestamp = time.monotonic()

    def _emit_log(self, level: str, message: str) -> None:
        if self._log_emitter:
            with contextlib.suppress(Exception):
                self._log_emitter(level, message)
