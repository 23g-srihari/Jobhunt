"""Contracts and domain models for AI job-to-resume matching."""

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field


@dataclass(frozen=True, slots=True)
class JobMatchTarget:
    """Encapsulates job posting attributes required for AI evaluation."""

    job_id: str
    role: str
    company: str
    location: str
    description: str


@dataclass(frozen=True, slots=True)
class MatchingEngineConfig:
    """Configurable knobs for AI matching batch execution."""

    concurrency: int = 5
    match_threshold: int = 70
    limit: int = 50


class ResumeEvaluation(BaseModel):
    """Evaluation score and reasoning for an individual resume slot."""

    model_config = ConfigDict(frozen=True)

    slot: int = Field(ge=1, le=4, description="Resume slot number (1-4)")
    custom_name: str = Field(min_length=1, description="Custom name of the resume")
    score: int = Field(ge=0, le=100, description="Match score percentage (0-100)")
    reasoning: str = Field(description="Explanation of fit or missing requirements")


class JobMatchEvaluationResult(BaseModel):
    """Evaluation outcome for a single job against all candidate resumes."""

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
    key_match_summary: str = Field(description="Concise summary rationale")


@dataclass(frozen=True, slots=True)
class MatchBatchReport:
    """Outcome report for an AI matching sweep."""

    total_processed: int
    approved_count: int
    rejected_count: int
    failed_count: int
    duration_seconds: float
