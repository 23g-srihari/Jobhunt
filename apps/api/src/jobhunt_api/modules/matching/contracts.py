"""Contracts and domain models for AI job-to-resume matching."""

from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ExperienceVerdict(StrEnum):
    """Categorical verdict for candidate experience vs job requirement."""

    EXCEEDS = "EXCEEDS"
    MEETS = "MEETS"
    UNDER = "UNDER"
    UNSPECIFIED = "UNSPECIFIED"


@dataclass(frozen=True, slots=True)
class JobMatchTarget:
    """Encapsulates job posting attributes required for AI evaluation."""

    job_id: str
    role: str
    company: str
    location: str
    description: str
    is_remote: bool = False
    date_posted: str | None = None


@dataclass(frozen=True, slots=True)
class MatchingEngineConfig:
    """Configurable knobs for AI matching batch execution."""

    concurrency: int = 5
    match_threshold: int = 70
    limit: int = 50
    settings_manager: object | None = None


class InterviewRound(BaseModel):
    """Predicted interview stage with specific focus topics."""

    model_config = ConfigDict(frozen=True)

    round_number: int = Field(ge=1, le=10, description="Round sequence number")
    round_name: str = Field(min_length=1, description="Name of the interview round")
    focus_areas: str = Field(description="Key focus areas, topics, and question types")


class ResumeEvaluation(BaseModel):
    """Evaluation score, experience verdict, and breakdown for a single resume."""

    model_config = ConfigDict(frozen=True)

    slot: int = Field(ge=1, le=4, description="Resume slot number (1-4)")
    custom_name: str = Field(min_length=1, description="Custom name of the resume")
    years_of_experience: float = Field(
        ge=0.0, le=50.0, description="Resume profile experience"
    )
    score: int = Field(ge=0, le=100, description="Match score percentage (0-100)")
    experience_verdict: ExperienceVerdict = Field(
        default=ExperienceVerdict.UNSPECIFIED,
        description="Experience alignment verdict",
    )
    matching_skills: list[str] = Field(
        default_factory=list, description="Skills matched with job requirements"
    )
    gap_skills: list[str] = Field(
        default_factory=list, description="Required skills missing from this resume"
    )
    reasoning: str = Field(description="Explanation of fit or missing requirements")


class JobMatchEvaluationResult(BaseModel):
    """Comprehensive evaluation outcome for a single job against resumes."""

    model_config = ConfigDict(frozen=True)

    evaluations: tuple[ResumeEvaluation, ...] = Field(
        min_length=1,
        description="Individual scores for all evaluated resumes",
    )
    best_slot: int = Field(ge=1, le=4, description="Slot with the highest score")
    best_resume_name: str = Field(
        min_length=1, description="Name of the best-fit resume"
    )
    highest_score: int = Field(ge=0, le=100, description="Top score achieved")
    experience_required_range: str = Field(
        default="Not specified",
        description="Stated experience in job posting (e.g. 1-3 Years)",
    )
    key_match_summary: str = Field(description="Concise executive summary rationale")
    top_matching_skills: list[str] = Field(
        default_factory=list,
        description="Key skills shared between job and winning resume",
    )
    critical_gaps: list[str] = Field(
        default_factory=list,
        description="Critical skills required by job but missing from winning resume",
    )
    salary_estimate: str = Field(
        default="Market Rate (Location not specified)",
        description="Location-derived salary estimate (e.g. ₹25L - ₹35L CTC)",
    )
    interview_prep_topics: list[str] = Field(
        default_factory=list,
        description="Comprehensive list of technical topics to study for role",
    )
    interview_rounds: list[InterviewRound] = Field(
        default_factory=list,
        description="Predicted interview round stages with focus areas",
    )
    referral_message: str = Field(
        default="",
        description="Tailored, human-sounding LinkedIn referral outreach pitch",
    )


@dataclass(frozen=True, slots=True)
class MatchBatchReport:
    """Outcome report for an AI matching sweep."""

    total_processed: int
    approved_count: int
    rejected_count: int
    failed_count: int
    duration_seconds: float
