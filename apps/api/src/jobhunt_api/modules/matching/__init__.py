"""AI Job-to-Resume Matching module."""

from .contracts import (
    ExperienceVerdict,
    InterviewRound,
    JobMatchEvaluationResult,
    JobMatchTarget,
    MatchBatchReport,
    MatchingEngineConfig,
    ResumeEvaluation,
)
from .evaluator import JobMatchEvaluator
from .prompt import (
    SYSTEM_PROMPT,
    build_matching_user_prompt,
    extract_json_from_llm_response,
    parse_llm_matching_response,
    sanitize_text,
)
from .service import JobMatchingBatchEngine
from .settings import (
    DEFAULT_CONCURRENCY,
    DEFAULT_FALLBACK_MODEL,
    DEFAULT_MATCH_THRESHOLD,
    DEFAULT_SELECTED_MODEL,
    MatchingSettings,
    MatchingSettingsManager,
    MatchingSettingsPublic,
    MatchingSettingsUpdate,
    is_masked_key,
    mask_api_key,
)

__all__ = [
    "DEFAULT_CONCURRENCY",
    "DEFAULT_FALLBACK_MODEL",
    "DEFAULT_MATCH_THRESHOLD",
    "DEFAULT_SELECTED_MODEL",
    "SYSTEM_PROMPT",
    "ExperienceVerdict",
    "InterviewRound",
    "JobMatchEvaluationResult",
    "JobMatchEvaluator",
    "JobMatchTarget",
    "JobMatchingBatchEngine",
    "MatchBatchReport",
    "MatchingEngineConfig",
    "MatchingSettings",
    "MatchingSettingsManager",
    "MatchingSettingsPublic",
    "MatchingSettingsUpdate",
    "ResumeEvaluation",
    "build_matching_user_prompt",
    "extract_json_from_llm_response",
    "is_masked_key",
    "mask_api_key",
    "parse_llm_matching_response",
    "sanitize_text",
]
