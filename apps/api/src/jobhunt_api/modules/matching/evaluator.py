"""Abstract interface for AI job-to-resume evaluators."""

from abc import ABC, abstractmethod
from collections.abc import Sequence

from ..resumes import ResumeDetail
from .contracts import JobMatchEvaluationResult, JobMatchTarget


class EvaluationFatalError(Exception):
    """Fatal non-transient evaluator error that trips the batch circuit breaker."""


class JobMatchEvaluator(ABC):
    """Abstract port for evaluating a single job posting against candidate resumes."""

    @abstractmethod
    async def evaluate_job(
        self,
        target: JobMatchTarget,
        resumes: Sequence[ResumeDetail],
    ) -> JobMatchEvaluationResult:
        """Evaluate a single job description against 1-4 resumes simultaneously."""
        raise NotImplementedError
