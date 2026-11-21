"""Transport schemas for AI job matching and approved jobs endpoints."""

import contextlib
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MatchingBatchResponse(BaseModel):
    """Execution summary returned after an AI matching batch completes."""

    model_config = ConfigDict(frozen=True)

    status: str = Field(
        description="Run outcome status, e.g. COMPLETED or STOPPED"
    )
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

    is_running: bool = Field(
        description="Whether a matching batch is actively running"
    )
    pending_jobs_count: int = Field(
        ge=0, description="Enriched jobs pending evaluation"
    )
    can_run: bool = Field(
        description="Whether all prerequisites are satisfied to run"
    )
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

    status: str = Field(
        description="'ok' if connection succeeded, 'error' otherwise"
    )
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
        prompt_p, comp_p, cached_p = 0.0, 0.0, 0.0
        with contextlib.suppress(ValueError, TypeError):
            prompt_p = float(pricing.get("prompt") or 0.0) * 1_000_000
            comp_p = float(pricing.get("completion") or 0.0) * 1_000_000
            cached_p = float(pricing.get("cached_prompt") or prompt_p * 0.25)

        ctx_len = 4096
        with contextlib.suppress(ValueError, TypeError):
            ctx_len = int(item.get("context_length") or 4096)

        is_free = mid.endswith(":free") or (prompt_p == 0.0 and comp_p == 0.0)
        parsed.append(
            OpenRouterModelInfo(
                id=mid,
                name=str(item.get("name") or mid),
                context_length=ctx_len,
                prompt_price_per_m=round(prompt_p, 4),
                cached_prompt_price_per_m=round(cached_p, 4),
                completion_price_per_m=round(comp_p, 4),
                supports_caching=not is_free,
                is_free=is_free,
            )
        )
    return parsed


class ApprovedJobSummary(BaseModel):
    """Summary item of an approved job for table view."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    role: str
    company: str
    location: str
    job_link: str
    direct_job_link: str | None = None
    date_posted: str | None = None
    is_remote: bool
    matched_slot: int
    matched_name: str
    score: int
    rationale: str
    salary_estimate: str
    is_applied: bool
    applied_at: str | None = None
    created_at: str


class ApprovedJobsListResponse(BaseModel):
    """Paginated list of approved jobs."""

    model_config = ConfigDict(frozen=True)

    total_count: int = Field(
        ge=0, description="Total matching approved jobs count"
    )
    jobs: list[ApprovedJobSummary] = Field(description="List of approved jobs")


class ApprovedJobDetailResponse(BaseModel):
    """Complete tactical intelligence for the job details drawer."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    role: str
    company: str
    location: str
    job_link: str
    direct_job_link: str | None = None
    matched_slot: int
    matched_name: str
    score: int
    rationale: str
    experience_required_range: str
    top_matching_skills: list[str]
    critical_gaps: list[str]
    salary_estimate: str
    referral_message: str
    interview_prep_topics: list[str]
    interview_rounds: list[dict[str, object]]
    all_scores: list[dict[str, object]]
    is_applied: bool
    applied_at: str | None = None
    created_at: str


class JobAppliedUpdateRequest(BaseModel):
    """Payload to toggle applied status of an approved job."""

    model_config = ConfigDict(frozen=True)

    is_applied: bool = Field(description="True if applied, False to unmark")


class JobAppliedUpdateResponse(BaseModel):
    """Response after toggling applied status."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    is_applied: bool
    applied_at: str | None = None
