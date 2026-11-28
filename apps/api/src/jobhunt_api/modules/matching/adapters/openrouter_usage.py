"""OpenRouter usage extraction and live API key credit telemetry helpers."""

import contextlib
from dataclasses import dataclass

import httpx

OPENROUTER_KEY_URL = "https://openrouter.ai/api/v1/key"


@dataclass(frozen=True, slots=True)
class OpenRouterCreditUsage:
    """Live USD spend and balance returned by OpenRouter GET /api/v1/key."""

    usage_usd: float
    usage_daily_usd: float
    usage_weekly_usd: float
    usage_monthly_usd: float
    limit_usd: float | None
    limit_remaining_usd: float | None
    is_free_tier: bool
    label: str | None = None


def _to_int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int | float):
        return max(0, int(value))
    if isinstance(value, str):
        with contextlib.suppress(ValueError):
            return max(0, int(float(value)))
    return 0


def _to_float(value: object, *, allow_none: bool = False) -> float | None:
    if value is None and allow_none:
        return None
    if isinstance(value, bool):
        return None if allow_none else 0.0
    if isinstance(value, int | float):
        return round(max(0.0, float(value)), 6)
    if isinstance(value, str):
        with contextlib.suppress(ValueError):
            return round(max(0.0, float(value)), 6)
    return None if allow_none else 0.0


def extract_token_counts(payload: dict[str, object]) -> tuple[int, int]:
    """Extract (input_tokens, output_tokens) from OpenRouter completion JSON."""
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return 0, 0
    prompt_tokens = _to_int(usage.get("prompt_tokens") or usage.get("input_tokens"))
    completion_tokens = _to_int(
        usage.get("completion_tokens") or usage.get("output_tokens")
    )
    return prompt_tokens, completion_tokens


def extract_cached_token_counts(payload: dict[str, object]) -> int:
    """Extract cached input token count from OpenRouter completion usage JSON."""
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return 0
    for key in ("prompt_tokens_details", "input_tokens_details"):
        details = usage.get(key)
        if isinstance(details, dict) and "cached_tokens" in details:
            return _to_int(details.get("cached_tokens"))
    return _to_int(usage.get("cached_tokens"))


def extract_usage_cost(payload: dict[str, object]) -> float:
    """Extract USD cost reported inside OpenRouter completion usage JSON."""
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return 0.0
    cost = _to_float(usage.get("cost"))
    return cost or 0.0


async def fetch_openrouter_key_usage(
    api_key: str,
    *,
    timeout: float = 4.0,
) -> OpenRouterCreditUsage | None:
    """Query OpenRouter /api/v1/key for live USD credit spend, failing open."""
    cleaned = api_key.strip()
    if not cleaned:
        return None
    headers = {
        "Authorization": f"Bearer {cleaned}",
        "HTTP-Referer": "http://localhost:3000",
        "X-Title": "JobHunt Desktop",
    }
    with contextlib.suppress(Exception):
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(OPENROUTER_KEY_URL, headers=headers)
        if response.status_code != 200:
            return None
        data = response.json().get("data")
        if not isinstance(data, dict):
            return None
        return OpenRouterCreditUsage(
            usage_usd=_to_float(data.get("usage")) or 0.0,
            usage_daily_usd=_to_float(data.get("usage_daily")) or 0.0,
            usage_weekly_usd=_to_float(data.get("usage_weekly")) or 0.0,
            usage_monthly_usd=_to_float(data.get("usage_monthly")) or 0.0,
            limit_usd=_to_float(data.get("limit"), allow_none=True),
            limit_remaining_usd=_to_float(data.get("limit_remaining"), allow_none=True),
            is_free_tier=bool(data.get("is_free_tier", False)),
            label=str(data.get("label")) if data.get("label") else None,
        )
    return None
