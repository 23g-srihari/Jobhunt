"""Transport schemas for AI job matching endpoints."""

import contextlib
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MatchingBatchResponse(BaseModel):
    """Execution summary returned after an AI matching batch completes."""

    model_config = ConfigDict(frozen=True)

    status: str = Field(description="Run outcome status, e.g. COMPLETED or STOPPED")
    total_processed: int = Field(ge=0, description="Total jobs evaluated")
    approved_count: int = Field(ge=0, description="Jobs scoring >= threshold")
    rejected_count: int = Field(ge=0, description="Jobs scoring < threshold")
    failed_count: int = Field(
        ge=0, description="Jobs that encountered evaluation errors"
    )
    duration_seconds: float = Field(
        ge=0.0, description="Total batch duration in seconds"
    )
    message: str = Field(description="Human-readable execution summary")


class MatchingStatusResponse(BaseModel):
    """Pre-condition guard and active status for AI matching sweep."""

    model_config = ConfigDict(frozen=True)

    is_running: bool = Field(description="Whether a matching batch is actively running")
    pending_jobs_count: int = Field(
        ge=0, description="Enriched jobs pending evaluation"
    )
    can_run: bool = Field(description="Whether all prerequisites are satisfied to run")
    missing_requirements: list[str] = Field(
        default_factory=list,
        description="List of blocking prerequisites (empty if ready)",
    )


class ConnectionTestRequest(BaseModel):
    """Request payload to test an OpenRouter API key."""

    model_config = ConfigDict(frozen=True)

    api_key: str | None = Field(
        default=None,
        description="Optional API key to test; tests stored key if omitted",
    )


class ConnectionTestResponse(BaseModel):
    """Response returned from OpenRouter API connection test."""

    model_config = ConfigDict(frozen=True)

    status: str = Field(description="'ok' if connection succeeded, 'error' otherwise")
    valid: bool = Field(description="Whether the tested key is authorized")
    message: str = Field(description="Human-readable validation message")


class OpenRouterModelInfo(BaseModel):
    """Model metadata with live normalized pricing per 1M tokens."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(description="OpenRouter model identifier")
    name: str = Field(description="Human-friendly model display name")
    context_length: int = Field(ge=0, description="Max token context window")
    prompt_price_per_m: float = Field(
        ge=0.0, description="USD price per 1M prompt tokens"
    )
    cached_prompt_price_per_m: float = Field(
        ge=0.0, description="USD price per 1M cached prompt tokens"
    )
    completion_price_per_m: float = Field(
        ge=0.0, description="USD price per 1M completion tokens"
    )
    supports_caching: bool = Field(
        description="Whether model supports prompt prefix caching"
    )
    is_free: bool = Field(description="Whether model is free of token charges")


def _extract_cache_pricing(
    pricing: dict[str, Any], *, is_free: bool
) -> tuple[bool, float]:
    """Detect genuine prompt-caching support from OpenRouter pricing metadata."""
    if is_free:
        return False, 0.0
    raw_cache_val = pricing.get("input_cache_read")
    if raw_cache_val is None:
        raw_cache_val = pricing.get("cached_prompt")
    if raw_cache_val is None:
        return False, 0.0
    with contextlib.suppress(ValueError, TypeError):
        numeric = max(0.0, float(raw_cache_val))
        multiplier = 1_000_000 if numeric < 1 else 1
        return True, round(numeric * multiplier, 4)
    return False, 0.0


def parse_openrouter_models(
    data: list[dict[str, Any]],
) -> list[OpenRouterModelInfo]:
    """Parse dynamic OpenRouter model catalog into validated schemas."""
    parsed: list[OpenRouterModelInfo] = []
    for item in data:
        mid = str(item.get("id") or "").strip()
        if not mid:
            continue

        arch = item.get("architecture") or {}
        modality = str(arch.get("modality") or "").lower()
        if modality and not modality.endswith("->text") and modality != "text":
            continue

        pricing = item.get("pricing") or {}
        prompt_p, comp_p = 0.0, 0.0
        with contextlib.suppress(ValueError, TypeError):
            prompt_p = max(0.0, float(pricing.get("prompt") or 0.0) * 1_000_000)
            comp_p = max(0.0, float(pricing.get("completion") or 0.0) * 1_000_000)

        ctx_len = 4096
        with contextlib.suppress(ValueError, TypeError):
            ctx_len = max(0, int(item.get("context_length") or 4096))

        is_free = (
            mid.endswith(":free")
            or mid == "openrouter/free"
            or (prompt_p == 0.0 and comp_p == 0.0)
        )
        supports_caching, cached_p = _extract_cache_pricing(
            pricing if isinstance(pricing, dict) else {}, is_free=is_free
        )
        parsed.append(
            OpenRouterModelInfo(
                id=mid,
                name=str(item.get("name") or mid),
                context_length=ctx_len,
                prompt_price_per_m=round(prompt_p, 4),
                cached_prompt_price_per_m=cached_p,
                completion_price_per_m=round(comp_p, 4),
                supports_caching=supports_caching,
                is_free=is_free,
            )
        )
    return parsed
