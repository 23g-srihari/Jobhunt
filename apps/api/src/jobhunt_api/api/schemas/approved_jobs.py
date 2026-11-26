"""Transport schemas and row mappers for AI approved jobs endpoints."""

import contextlib
import json
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field

PipelineStage = Literal[
    "TAILORED",
    "APPLIED",
    "SCREENING",
    "TECHNICAL",
    "ACCEPTED",
    "GHOSTED",
    "REJECTED",
]


class ApprovedJobSummary(BaseModel):
    """Summary item of an approved job for list and grid views."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    source: str = "LINKEDIN"
    role: str
    company: str
    location: str
    job_link: str
    direct_job_link: str | None = None
    date_posted: str | None = None
    is_remote: bool = False
    matched_slot: int
    matched_name: str
    score: int
    rationale: str = ""
    salary_estimate: str
    pipeline_stage: str = "TAILORED"
    is_applied: bool = False
    applied_at: str | None = None
    created_at: str


class ApprovedJobsListResponse(BaseModel):
    """Paginated list of approved jobs."""

    model_config = ConfigDict(frozen=True)

    total_count: int
    jobs: list[ApprovedJobSummary]


class ApprovedJobDetailResponse(BaseModel):
    """Full detail view of an approved job."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    source: str = "LINKEDIN"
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
    matched_name: str
    score: int
    experience_required_range: str
    match_rationale: str
    top_matching_skills: list[str]
    critical_gaps: list[str]
    salary_estimate: str
    interview_prep_topics: list[str]
    interview_rounds: list[dict[str, Any]]
    referral_message: str
    all_scores: list[Any]
    pipeline_stage: str = "TAILORED"
    user_notes: str = ""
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
    pipeline_stage: str = "TAILORED"
    message: str


class JobStageUpdateRequest(BaseModel):
    """Request payload to update manual job pipeline stage."""

    model_config = ConfigDict(frozen=True)

    stage: PipelineStage = Field(description="Target pipeline stage for this job")


class JobStageUpdateResponse(BaseModel):
    """Response returned after updating a job pipeline stage."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    pipeline_stage: str
    is_applied: bool
    applied_at: str | None = None
    message: str


class JobNotesUpdateRequest(BaseModel):
    """Request payload to persist candidate notes on a job."""

    model_config = ConfigDict(frozen=True)

    notes: str = Field(max_length=20000)


class JobNotesUpdateResponse(BaseModel):
    """Response returned after updating candidate notes."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    user_notes: str
    message: str


class MatchingTelemetryResponse(BaseModel):
    """Aggregate SQLite pipeline telemetry counts for dashboard KPIs."""

    model_config = ConfigDict(frozen=True)

    raw_jobs_found: int
    approved_jobs_total: int
    high_quality_count: int
    match_threshold: int
    tailored_count: int
    applied_count: int
    interviews_count: int
    accepted_count: int
    rejected_count: int
    ghosted_count: int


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
        source=str(r.get("source") or "LINKEDIN"),
        role=str(r["role"]),
        company=str(r.get("company") or ""),
        location=str(r.get("location") or ""),
        job_link=str(r["job_link"]),
        direct_job_link=(
            str(r["direct_job_link"]) if r.get("direct_job_link") else None
        ),
        date_posted=str(r["date_posted"]) if r.get("date_posted") else None,
        is_remote=bool(r.get("is_remote", False)),
        matched_slot=int(cast(int, r["matched_resume_slot"])),
        matched_name=str(r["matched_resume_name"]),
        score=int(cast(int, r["match_score"])),
        rationale=str(r.get("match_rationale") or ""),
        salary_estimate=str(r.get("salary_estimate") or "Market Rate"),
        pipeline_stage=str(r.get("pipeline_stage") or "TAILORED"),
        is_applied=bool(r.get("is_applied", 0)),
        applied_at=str(r["applied_at"]) if r.get("applied_at") else None,
        created_at=str(r["created_at"]),
    )


def row_to_approved_detail(row: dict[str, Any]) -> ApprovedJobDetailResponse:
    """Convert database row to ApprovedJobDetailResponse transport model."""
    return ApprovedJobDetailResponse(
        job_id=str(row["job_id"]),
        source=str(row.get("source") or "LINKEDIN"),
        role=str(row["role"]),
        company=str(row.get("company") or ""),
        location=str(row.get("location") or ""),
        job_link=str(row["job_link"]),
        direct_job_link=(
            str(row["direct_job_link"]) if row.get("direct_job_link") else None
        ),
        date_posted=str(row["date_posted"]) if row.get("date_posted") else None,
        description=str(row.get("description") or ""),
        is_remote=bool(row.get("is_remote", False)),
        collected_at=str(row.get("collected_at") or row.get("created_at") or ""),
        matched_resume_slot=int(cast(int, row["matched_resume_slot"])),
        matched_name=str(row["matched_resume_name"]),
        score=int(cast(int, row["match_score"])),
        experience_required_range=str(
            row.get("experience_required_range") or "Not specified"
        ),
        match_rationale=str(row["match_rationale"]),
        top_matching_skills=parse_json_list(row.get("top_matching_skills")),
        critical_gaps=parse_json_list(row.get("critical_gaps")),
        salary_estimate=str(row.get("salary_estimate") or "Market Rate"),
        referral_message=str(row.get("referral_message") or ""),
        interview_prep_topics=parse_json_list(row.get("interview_prep_topics")),
        interview_rounds=parse_json_list(row.get("interview_rounds_json")),
        all_scores=parse_json_list(row.get("all_scores_json")),
        pipeline_stage=str(row.get("pipeline_stage") or "TAILORED"),
        user_notes=str(row.get("user_notes") or ""),
        is_applied=bool(row.get("is_applied", 0)),
        applied_at=str(row["applied_at"]) if row.get("applied_at") else None,
        created_at=str(row["created_at"]),
    )
