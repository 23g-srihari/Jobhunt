"""OpenRouter usage extraction and live API key credit telemetry helpers."""

import contextlib
from dataclasses import dataclass

import httpx

OPENROUTER_KEY_URL = "https://openrouter.ai/api/v1/key"
OPENROUTER_CREDITS_URL = "https://openrouter.ai/api/v1/credits"


@dataclass(frozen=True, slots=True)
class OpenRouterCreditUsage:
    """Live USD spend, key cap, free quota, and wallet balance from OpenRouter."""

    usage_usd: float
    usage_daily_usd: float
    usage_weekly_usd: float
    usage_monthly_usd: float
    limit_usd: float | None = None
    limit_remaining_usd: float | None = None
    is_free_tier: bool = False
    label: str | None = None
    account_balance_usd: float | None = None
    total_credits_usd: float | None = None
    limit_reset: str | None = None
    free_requests_used: int | None = None
    free_requests_limit: int | None = None
    free_requests_remaining: int | None = None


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


async def _fetch_credits_summary(
    client: httpx.AsyncClient,
    headers: dict[str, str],
) -> tuple[float | None, float | None]:
    """Return (total_credits_usd, remaining_balance_usd) from /api/v1/credits."""
    with contextlib.suppress(Exception):
        resp = await client.get(OPENROUTER_CREDITS_URL, headers=headers)
        if resp.status_code != 200:
            return None, None
        data = resp.json().get("data")
        if not isinstance(data, dict):
            return None, None
        total_credits = _to_float(data.get("total_credits"), allow_none=True)
        total_usage = _to_float(data.get("total_usage"), allow_none=True)
        if total_credits is None or total_usage is None:
            return None, None
        balance = (
            round(max(0.0, total_credits - total_usage), 6)
            if total_credits > 0
            else None
        )
        return total_credits, balance
    return None, None


def _parse_free_quota(
    data: dict[str, object],
) -> tuple[int | None, int | None, int | None]:
    raw = data.get("free_model_daily_requests")
    if not isinstance(raw, dict):
        return None, None, None
    used = _to_int(raw.get("used"))
    limit = _to_int(raw.get("limit"))
    remaining = _to_int(raw.get("remaining"))
    return used, limit, remaining


async def fetch_openrouter_key_usage(
    api_key: str,
    *,
    timeout: float = 4.0,
) -> OpenRouterCreditUsage | None:
    """Query OpenRouter /api/v1/key and /api/v1/credits, failing open cleanly."""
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
            total_credits, balance = await _fetch_credits_summary(client, headers)
            used, req_limit, req_remaining = _parse_free_quota(data)
            raw_reset = data.get("limit_reset")
            limit_reset = str(raw_reset).strip() if raw_reset else None
            return OpenRouterCreditUsage(
                usage_usd=_to_float(data.get("usage")) or 0.0,
                usage_daily_usd=_to_float(data.get("usage_daily")) or 0.0,
                usage_weekly_usd=_to_float(data.get("usage_weekly")) or 0.0,
                usage_monthly_usd=_to_float(data.get("usage_monthly")) or 0.0,
                limit_usd=_to_float(data.get("limit"), allow_none=True),
                limit_remaining_usd=_to_float(
                    data.get("limit_remaining"), allow_none=True
                ),
                is_free_tier=bool(data.get("is_free_tier", False)),
                label=str(data.get("label")) if data.get("label") else None,
                account_balance_usd=balance,
                total_credits_usd=total_credits,
                limit_reset=limit_reset,
                free_requests_used=used,
                free_requests_limit=req_limit,
                free_requests_remaining=req_remaining,
            )
    return None
