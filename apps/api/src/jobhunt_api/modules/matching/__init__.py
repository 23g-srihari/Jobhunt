"""AI Job-to-Resume Matching module."""

from .contracts import (
    JobMatchEvaluationResult,
    JobMatchTarget,
    MatchBatchReport,
    MatchingEngineConfig,
    ResumeEvaluation,
)
from .evaluator import JobMatchEvaluator
from .service import JobMatchingBatchEngine

__all__ = [
    "JobMatchEvaluationResult",
    "JobMatchEvaluator",
    "JobMatchTarget",
    "JobMatchingBatchEngine",
    "MatchBatchReport",
    "MatchingEngineConfig",
    "ResumeEvaluation",
]
