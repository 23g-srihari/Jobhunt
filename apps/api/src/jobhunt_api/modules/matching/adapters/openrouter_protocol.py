"""OpenRouter exception types, KV-cache message builder, and HTTP protocol helpers."""

import contextlib
import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from ..evaluator import EvaluationFatalError
from ..prompt import SYSTEM_PROMPT
from .openrouter_usage import (
    extract_cached_token_counts,
    extract_token_counts,
    extract_usage_cost,
)

OPENROUTER_COMPLETIONS_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_AUTH_KEY_URL = "https://openrouter.ai/api/v1/auth/key"
DEFAULT_CONNECT_TIMEOUT_SECONDS = 10.0
DEFAULT_READ_TIMEOUT_SECONDS = 45.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_MAX_OUTPUT_TOKENS = 1200
MAX_RETRY_AFTER_CAP_SECONDS = 30.0
RETRY_BACKOFF_LADDER = (2.0, 6.0, 15.0)

HTTP_BAD_REQUEST = 400
HTTP_UNAUTHORIZED = 401
HTTP_PAYMENT_REQUIRED = 402
HTTP_FORBIDDEN = 403
HTTP_NOT_FOUND = 404
HTTP_TOO_MANY_REQUESTS = 429

_MISSING_MODEL_MARKERS = (
    "not found",
    "no endpoints",
    "does not exist",
    "invalid model",
    "unknown model",
    "is not a valid model",
)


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
    """Fatal on single tier: Raised on HTTP 429 when daily free quota is exceeded."""


class OpenRouterModelUnavailableError(OpenRouterFatalError):
    """Fatal: Raised when model is decommissioned, not found (404), or down."""


class OpenRouterTransientError(OpenRouterError):
    """Retryable: Raised on rate limits or server blips."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class OpenRouterUnsupportedCacheError(OpenRouterError):
    """Internal: Raised when upstream rejects multipart cache_control payload."""


@dataclass(frozen=True, slots=True)
class OpenRouterCompletionResult:
    """Parsed completion content and usage metrics from a 200 response."""

    content: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    cached_tokens: int
    model_used: str = ""


def build_default_http_client() -> httpx.AsyncClient:
    """Create shared pooled AsyncClient with bounded OpenRouter timeouts."""
    return httpx.AsyncClient(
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


def compute_backoff_sleep(
    attempt: int, response: httpx.Response | None = None
) -> float:
    """Extract Retry-After header or calculate jittered backoff delay."""
    if response is not None:
        retry_after = parse_retry_after(response.headers.get("Retry-After"))
        if retry_after is not None:
            return min(retry_after, MAX_RETRY_AFTER_CAP_SECONDS)
    ladder_idx = min(attempt - 1, len(RETRY_BACKOFF_LADDER) - 1)
    return max(1.0, RETRY_BACKOFF_LADDER[ladder_idx] * random.uniform(0.75, 1.25))


def safe_exc_detail(exc: Exception) -> str:
    """Normalize and truncate exception text with exception class prefix."""
    detail = " ".join(str(exc).split())
    if len(detail) > 200:
        detail = f"{detail[:197]}..."
    tag = f"[{exc.__class__.__name__}]"
    return f"{tag} {detail}" if detail else tag


def is_free_model(model: str) -> bool:
    """Return True when OpenRouter model ID targets free-tier routing."""
    cleaned = model.strip().lower()
    return cleaned.endswith(":free") or cleaned == "openrouter/free"


def resolve_effective_model(requested: str, response_model: str) -> str:
    """Resolve actual underlying model ID when using the openrouter/free router."""
    clean_req = requested.strip()
    clean_resp = response_model.strip()
    if clean_req == "openrouter/free" and clean_resp:
        if is_free_model(clean_resp):
            return clean_resp
        return f"{clean_resp}:free"
    return clean_req


def parse_retry_after(header_value: str | None) -> float | None:
    """Parse bounded Retry-After seconds from an HTTP header if valid."""
    if not header_value:
        return None
    with contextlib.suppress(ValueError):
        return min(max(0.0, float(header_value)), MAX_RETRY_AFTER_CAP_SECONDS)
    return None


def build_openrouter_messages(
    static_prefix: str, dynamic_suffix: str, *, use_cache_control: bool
) -> list[dict[str, Any]]:
    """Build plain or explicit KV cache_control OpenRouter chat messages."""
    if not use_cache_control:
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"{static_prefix}{dynamic_suffix}"},
        ]
    ephemeral = {"type": "ephemeral"}
    return [
        {
            "role": "system",
            "content": [
                {"type": "text", "text": SYSTEM_PROMPT, "cache_control": ephemeral}
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "text", "text": static_prefix, "cache_control": ephemeral},
                {"type": "text", "text": dynamic_suffix},
            ],
        },
    ]


def build_completion_request(
    api_key: str,
    model: str,
    static_prefix: str,
    dynamic_suffix: str,
    *,
    use_cache_control: bool,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Build OpenRouter request headers and JSON payload."""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": "http://localhost:3000",
        "X-Title": "JobHunt Desktop",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": build_openrouter_messages(
            static_prefix, dynamic_suffix, use_cache_control=use_cache_control
        ),
        "temperature": 0.1,
        "max_tokens": DEFAULT_MAX_OUTPUT_TOKENS,
        "response_format": {"type": "json_object"},
    }
    return headers, payload


def parse_completion_response(
    response: httpx.Response, *, requested_model: str = ""
) -> OpenRouterCompletionResult:
    """Validate 200 completion JSON and extract content plus token usage."""
    data = response.json()
    choices = data.get("choices")
    if not choices or not isinstance(choices, list):
        raise OpenRouterTransientError(
            "Malformed OpenRouter response: missing choices."
        )
    content = choices[0].get("message", {}).get("content")
    if not content or not str(content).strip():
        raise OpenRouterTransientError("OpenRouter returned empty message content.")
    inp, outp = extract_token_counts(data)
    raw_model = str(data.get("model") or "").strip()
    effective = (
        resolve_effective_model(requested_model, raw_model)
        if requested_model
        else raw_model
    )
    return OpenRouterCompletionResult(
        content=str(content),
        input_tokens=inp,
        output_tokens=outp,
        cost_usd=extract_usage_cost(data),
        cached_tokens=extract_cached_token_counts(data),
        model_used=effective,
    )


def record_usage_safely(
    recorder: Callable[..., None] | None,
    model: str,
    parsed: OpenRouterCompletionResult,
) -> None:
    """Invoke usage recorder callback without breaking older signatures."""
    if recorder is None:
        return
    effective = parsed.model_used or model
    try:
        recorder(
            effective,
            parsed.input_tokens,
            parsed.output_tokens,
            parsed.cost_usd,
            parsed.cached_tokens,
        )
    except TypeError:
        with contextlib.suppress(Exception):
            recorder(
                effective, parsed.input_tokens, parsed.output_tokens, parsed.cost_usd
            )
    except Exception:
        pass


def extract_error_message(response: httpx.Response) -> str:
    """Extract readable error string from an OpenRouter HTTP error response."""
    try:
        error_data = response.json().get("error", {})
        if isinstance(error_data, dict):
            return str(error_data.get("message") or response.text)
        return str(error_data)
    except Exception:
        return response.text


def raise_for_error_status(
    status: int,
    model: str,
    error_message: str,
    *,
    used_cache: bool,
    retry_after: float | None = None,
) -> None:
    """Map HTTP status codes into typed OpenRouter fatal or transient errors."""
    lower = error_message.lower()
    if status in (HTTP_UNAUTHORIZED, HTTP_FORBIDDEN):
        raise OpenRouterAuthenticationError(
            f"Authentication failed (HTTP {status}): {error_message}"
        )
    if status == HTTP_PAYMENT_REQUIRED:
        raise OpenRouterCreditExhaustedError(
            f"Credit balance depleted (HTTP 402): {error_message}"
        )
    is_cache_rejection = used_cache and (
        any(k in lower for k in ("cache", "ephemeral", "multipart"))
        or not any(m in lower for m in _MISSING_MODEL_MARKERS)
    )
    if status == HTTP_BAD_REQUEST and is_cache_rejection:
        raise OpenRouterUnsupportedCacheError(error_message)
    if status == HTTP_NOT_FOUND or (status == HTTP_BAD_REQUEST and "model" in lower):
        raise OpenRouterModelUnavailableError(
            f"Model '{model}' not found or removed on OpenRouter (HTTP {status}): "
            f"{error_message}"
        )
    if status == HTTP_TOO_MANY_REQUESTS:
        if "daily limit" in lower:
            raise OpenRouterDailyLimitError(
                f"Daily free quota exceeded (HTTP 429): {error_message}"
            )
        raise OpenRouterTransientError(
            f"Rate limit exceeded (HTTP 429) on {model}: {error_message}",
            retry_after=retry_after,
        )
    raise OpenRouterTransientError(
        f"OpenRouter error (HTTP {status}) on {model}: {error_message}",
        retry_after=retry_after,
    )


async def verify_openrouter_api_key(
    client: httpx.AsyncClient, api_key: str
) -> tuple[bool, str]:
    """Validate an OpenRouter API key via GET /api/v1/auth/key."""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": "http://localhost:3000",
        "X-Title": "JobHunt Desktop",
    }
    try:
        response = await client.get(
            OPENROUTER_AUTH_KEY_URL, headers=headers, timeout=10.0
        )
        if response.status_code == 200:
            data = response.json().get("data", {})
            label = data.get("label") or "Active Key"
            limit_info = data.get("limit") or "Unlimited"
            return True, f"Connected to OpenRouter ({label}, Limit: {limit_info})."
        if response.status_code in (HTTP_UNAUTHORIZED, HTTP_FORBIDDEN):
            return False, "Invalid OpenRouter API key (HTTP 401 Unauthorized)."
        return False, f"Connection test failed with HTTP status {response.status_code}."
    except Exception as exc:
        return False, f"Network error during connection test: {exc}"
