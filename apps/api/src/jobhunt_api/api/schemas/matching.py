"""Transport schemas for AI job matching and approved jobs endpoints."""

import contextlib
import json
from typing import Any, cast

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
            raw_prompt = float(pricing.get("prompt") or 0.0)
            prompt_p = max(0.0, raw_prompt * 1_000_000)
            raw_comp = float(pricing.get("completion") or 0.0)
            comp_p = max(0.0, raw_comp * 1_000_000)
            raw_cached = float(pricing.get("cached_prompt") or raw_prompt * 0.25)
            multiplier = 1_000_000 if raw_cached < 1 else 1
            cached_p = max(0.0, raw_cached * multiplier)

        ctx_len = 4096
        with contextlib.suppress(ValueError, TypeError):
            raw_ctx = int(item.get("context_length") or 4096)
            ctx_len = max(0, raw_ctx)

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
    matched_resume_name: str
    match_score: int
    salary_estimate: str
    created_at: str
    is_applied: bool = False
    applied_at: str | None = None


class ApprovedJobsListResponse(BaseModel):
    """Paginated or complete list of approved jobs."""

    model_config = ConfigDict(frozen=True)

    total: int
    items: list[ApprovedJobSummary]


class ApprovedJobDetailResponse(BaseModel):
    """Full detail view of an approved job for drill-down modal."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    role: str
    company: str
    location: str
    job_link: str
    direct_job_link: str | None = None
    date_posted: str | None = None
    description: str | None = None
    is_remote: bool = False
    collected_at: str
    matched_resume_slot: int
    matched_resume_name: str
    match_score: int
    experience_required_range: str
    match_rationale: str
    top_matching_skills: list[str]
    critical_gaps: list[str]
    salary_estimate: str
    interview_prep_topics: list[str]
    interview_rounds: list[dict[str, Any]]
    referral_message: str
    all_scores: dict[str, int]
    is_applied: bool = False
    applied_at: str | None = None
    created_at: str


class JobAppliedUpdateRequest(BaseModel):
    """Request payload to toggle or set applied status."""

    model_config = ConfigDict(frozen=True)

    is_applied: bool


class JobAppliedUpdateResponse(BaseModel):
    """Response returned after updating applied status."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    is_applied: bool
    applied_at: str | None = None
    message: str


def parse_json_list(val: object) -> list[Any]:
    """Parse JSON string into a list safely, returning empty list on failure."""
    if val:
        with contextlib.suppress(Exception):
            res = json.loads(str(val))
            if isinstance(res, list):
                return res
    return []


def row_to_approved_summary(r: dict[str, Any]) -> ApprovedJobSummary:
    """Convert database row to ApprovedJobSummary transport model."""
    return ApprovedJobSummary(
        job_id=str(r["job_id"]),
        role=str(r["role"]),
        company=str(r.get("company") or ""),
        location=str(r.get("location") or ""),
        job_link=str(r["job_link"]),
        direct_job_link=(
            str(r["direct_job_link"]) if r.get("direct_job_link") else None
        ),
        date_posted=str(r.get("date_posted") or ""),
        matched_resume_name=str(r["matched_resume_name"]),
        match_score=int(cast(int, r["match_score"])),
        salary_estimate=str(r.get("salary_estimate") or "Market Rate"),
        created_at=str(r["created_at"]),
        is_applied=bool(r.get("is_applied", 0)),
        applied_at=str(r["applied_at"]) if r.get("applied_at") else None,
    )


def row_to_approved_detail(row: dict[str, Any]) -> ApprovedJobDetailResponse:
    """Convert database row to ApprovedJobDetailResponse transport model."""
    return ApprovedJobDetailResponse(
        job_id=str(row["job_id"]),
        role=str(row["role"]),
        company=str(row.get("company") or ""),
        location=str(row.get("location") or ""),
        job_link=str(row["job_link"]),
        direct_job_link=(
            str(row["direct_job_link"]) if row.get("direct_job_link") else None
        ),
        date_posted=str(row.get("date_posted") or ""),
        description=str(row.get("description") or ""),
        is_remote=bool(row.get("is_remote", False)),
        collected_at=str(row.get("collected_at") or row.get("created_at") or ""),
        matched_resume_slot=int(cast(int, row["matched_resume_slot"])),
        matched_name=str(row["matched_resume_name"]),
        score=int(cast(int, row["match_score"])),
        match_rationale=str(row["match_rationale"]),
        experience_required_range=str(
            row.get("experience_required_range") or "Not specified"
        ),
        top_matching_skills=parse_json_list(row.get("top_matching_skills")),
        critical_gaps=parse_json_list(row.get("critical_gaps")),
        salary_estimate=str(row.get("salary_estimate") or "Market Rate"),
        referral_message=str(row.get("referral_message") or ""),
        interview_prep_topics=parse_json_list(row.get("interview_prep_topics")),
        interview_rounds=parse_json_list(row.get("interview_rounds_json")),
        all_scores=parse_json_list(row.get("all_scores_json")),
        is_applied=bool(row.get("is_applied", 0)),
        applied_at=str(row["applied_at"]) if row.get("applied_at") else None,
        created_at=str(row["created_at"]),
    )
