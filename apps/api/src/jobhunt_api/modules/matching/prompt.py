"""Input sanitization and output parsing for AI matching."""

import html
import json
import re
from collections.abc import Sequence

from pydantic import ValidationError

from ..resumes import ResumeDetail
from .contracts import JobMatchEvaluationResult, JobMatchTarget

_HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
_MULTIPLE_SPACES = re.compile(r"[ \t]+")
_MULTIPLE_NEWLINES = re.compile(r"\n{3,}")


def sanitize_text(text: str) -> str:
    """Strip raw HTML tags, unescape HTML entities, and normalize whitespace."""
    if not text:
        return ""
    cleaned = _HTML_TAG_PATTERN.sub(" ", text)
    cleaned = html.unescape(cleaned)
    lines = [_MULTIPLE_SPACES.sub(" ", line).strip() for line in cleaned.splitlines()]
    compact = "\n".join(lines)
    return _MULTIPLE_NEWLINES.sub("\n\n", compact).strip()


def build_matching_user_prompt(
    target: JobMatchTarget,
    resumes: Sequence[ResumeDetail],
) -> str:
    """Format single job target and 1-4 resumes with explicit YoE badges and schema."""
    if not resumes:
        raise ValueError("At least 1 active resume is required for AI evaluation.")
    if len(resumes) > 4:
        raise ValueError(f"Maximum 4 resumes supported, got {len(resumes)}.")

    sanitized_desc = sanitize_text(target.description) or "No description provided."
    company = target.company.strip() if target.company else ""
    company_label = company if company else "Unspecified"

    loc = target.location.strip() if target.location else ""
    location_label = loc if loc else "Unspecified"

    remote_label = "Yes" if target.is_remote else "No"

    resume_sections: list[str] = []
    for r in resumes:
        sanitized_resume = sanitize_text(r.raw_markdown)
        resume_sections.append(
            f"--- RESUME SLOT {r.slot}: {r.custom_name} ---\n"
            f"Verified Candidate Experience: {r.years_of_experience:.1f} Years\n"
            f"Resume Content:\n{sanitized_resume}\n"
        )

    resumes_text = "\n".join(resume_sections)
    schema_json = json.dumps(JobMatchEvaluationResult.model_json_schema(), indent=2)

    return (
        f"### TARGET JOB POSTING TO EVALUATE\n"
        f"- Role: {target.role}\n"
        f"- Company: {company_label}\n"
        f"- Location: {location_label}\n"
        f"- Remote: {remote_label}\n"
        f"- Description:\n{sanitized_desc}\n\n"
        f"### CANDIDATE RESUMES TO EVALUATE ({len(resumes)} profiles)\n"
        f"{resumes_text}\n"
        f"### MANDATORY JSON OUTPUT SCHEMA\n"
        f"Respond ONLY with a single JSON object adhering strictly to this schema:\n"
        f"{schema_json}"
    )


def extract_json_from_llm_response(raw_text: str) -> str:
    """Extract raw JSON substring from LLM response, stripping fences and chit-chat."""
    if not raw_text or not raw_text.strip():
        raise ValueError("Empty response received from LLM.")

    text = raw_text.strip()

    # If wrapped in markdown code fence (```json ... ``` or ``` ... ```)
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    # Find the outermost JSON curly braces
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace == -1 or last_brace == -1 or last_brace <= first_brace:
        raise ValueError("No valid JSON object structure found in LLM response.")

    return text[first_brace : last_brace + 1]


def parse_llm_matching_response(raw_text: str) -> JobMatchEvaluationResult:
    """Parse, extract JSON, and validate LLM output into JobMatchEvaluationResult."""
    clean_json_str = extract_json_from_llm_response(raw_text)
    try:
        data = json.loads(clean_json_str)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON in LLM response: {exc}") from exc

    try:
        return JobMatchEvaluationResult.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"LLM response violated schema: {exc}") from exc
