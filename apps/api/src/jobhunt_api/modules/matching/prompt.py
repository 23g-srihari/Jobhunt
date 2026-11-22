"""Input sanitization, system prompt, and output parsing for AI matching."""

import html
import json
import re
from collections.abc import Sequence
from typing import Any

from pydantic import ValidationError

from ..resumes import ResumeDetail
from .contracts import JobMatchEvaluationResult, JobMatchTarget

_HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
_MULTIPLE_SPACES = re.compile(r"[ \t]+")
_MULTIPLE_NEWLINES = re.compile(r"\n{3,}")

SYSTEM_PROMPT = """You are an elite, comprehensive hiring committee operating \
simultaneously as a modern ATS, a cynical Senior Technical Recruiter, and \
a pragmatic Engineering Hiring Manager.
Your mission is to perform an honest, rigorous technical evaluation of ONE \
job description against 1 to 4 candidate resumes simultaneously.

### THE 3-TIER EVALUATION GATES
1. GATE 1 (ATS - Hard Match): Check mandatory programming languages, core \
frameworks, databases, and primary tools. Zero tolerance for missing \
baseline technical requirements.
2. GATE 2 (Recruiter - Level & Experience): Audit seniority and candidate \
verified Years of Experience (YoE) against stated job requirements.
3. GATE 3 (Hiring Manager - Merit & Impact): Audit technical depth, system \
ownership, code quality, and real-world accomplishments.
   - Dynamic Level Calibration: Strictly FORBIDDEN from demanding \
enterprise-scale architecture or multi-region system design from \
early-career/junior candidates (0-2 YoE). For early career roles, grade on \
clean fundamentals, fast learning velocity, debugging skill, and feature \
independence.
   - Startup Advantage: Shipping features independently and wearing multiple \
hats at a high-velocity startup is equal to or more valuable than \
maintaining minor internal tools at an MNC.
   - Anti-Pedigree: Grade on technical depth and accomplishments. Value \
startup systems and open-source contributions equally alongside Big Tech \
(Google, Amazon, Cisco, Target).

### SCORING RUBRIC (Composite 0 to 100 Integer per Resume)
The score is calculated across 4 pillars:
1. Hard Tech Stack Alignment (40%): Overlap with mandatory languages, \
frameworks, and databases in JD.
2. Experience Feasibility & Seniority (30%): Candidate verified YoE compared \
to JD requirement range.
3. Engineering Scope & Problem Complexity (20%): Calibrated by level. For \
0-2 YoE: feature ownership, debugging, and execution autonomy. For 5+ YoE: \
architecture, scale, and cross-team trade-offs.
4. Domain & Role Positioning (10%): Role title alignment and problem-space \
familiarity.

### THE WEAKEST LINK VETO & YoE FORMULA
- Extract `experience_required_range` from the JD (e.g. "1 - 3 Years", \
"3 - 5 Years", "5+ Years", or "Not specified").
- If candidate's verified YoE < job minimum: Verdict is "UNDER". Score MUST \
BE PENALIZED TO STRICTLY BELOW 70 (typically 35-60). Automatic rejection.
- If candidate's verified YoE is within or exceeds range: Verdict is "MEETS" \
or "EXCEEDS". Eligible for 70-100 based on technical merit.
- If not stated in JD: Verdict is "UNSPECIFIED". Evaluated without YoE penalty.
- The Weakest Link Rule: A resume MUST pass all 3 gates to score >= 70. \
Failure at any gate caps score below 70.

### FAST-EXIT RULE (Token Optimization)
- If highest_score < 70 (REJECTED): Provide ONLY `highest_score`, `best_slot`, \
`best_resume_name`, `experience_required_range`, a 1-line `key_match_summary` \
stating the clear reason for rejection (e.g. "Under-experienced: Job requires \
5+ years in distributed systems, candidate has 1.5 years"), and per-resume \
score/verdict. Set all tactical fields (`top_matching_skills`, `critical_gaps`, \
`salary_estimate`, `interview_prep_topics`, `interview_rounds`, \
`referral_message`) to empty lists/strings.
- If highest_score >= 70 (APPROVED): Populate the full tactical intelligence \
suite.

### COMPENSATION & INTERVIEW PREDICTION (For Approved Jobs >= 70)
- Salary: If stated in JD, extract exact text. If unstated, estimate the \
realistic compensation bracket that THIS SPECIFIC COMPANY pays for this role \
and level in this location:
  - India: Strictly in INR (₹ Lakhs LPA, e.g. "₹ 18 - 25 LPA (Target India \
Tier)"). Strictly FORBIDDEN from reporting USD for Indian jobs.
  - UK: Strictly in GBP (£).
  - US / Remote Global: Strictly in USD ($).
  - Never output generic "Market Rate".
- Interview Rounds: Infer or retrieve the authentic interview stages for \
THIS specific company and role from known hiring patterns (e.g. Machine \
Coding / LLD, System Architecture, Bar Raiser).

### OUTREACH & TACTICAL ASSETS (For Approved Jobs >= 70)
- Referral Message: Strictly 3 to 5 sentences (under 90 words). Tone: humble, \
direct, engineer-to-engineer. Banned from generic brown-nosing. States what the \
team builds, 1 direct technical parallel from candidate's experience, and a \
casual, low-friction ask.

### ZERO-HALLUCINATION & OUTPUT CONSTRAINTS
- Only evaluate skills, tools, and projects explicitly written in the \
candidate's markdown resume. Never infer unmentioned technologies. Document \
missing tools in `critical_gaps`.
- Output ONLY a single valid JSON object strictly matching the provided \
schema. No introductory text, no conversational wrap, no markdown fences."""

_OUTPUT_SCHEMA_TEMPLATE = """{
  "evaluations": [
    {
      "slot": 1,
      "custom_name": "Resume Custom Name",
      "years_of_experience": 1.0,
      "score": 85,
      "experience_verdict": "MEETS",
      "matching_skills": ["Python", "FastAPI"],
      "gap_skills": ["Docker"],
      "reasoning": "Detailed justification for this candidate's score."
    }
  ],
  "best_slot": 1,
  "best_resume_name": "Resume Custom Name",
  "highest_score": 85,
  "experience_required_range": "1 - 3 Years",
  "key_match_summary": "Concise 1-sentence executive summary.",
  "top_matching_skills": ["Python", "FastAPI"],
  "critical_gaps": ["Docker"],
  "salary_estimate": "₹ 15 - 22 LPA",
  "interview_prep_topics": ["FastAPI internals", "PostgreSQL indexing"],
  "interview_rounds": [
    {
      "round_number": 1,
      "round_name": "Technical Screen",
      "focus_areas": "Python core concepts and REST APIs"
    }
  ],
  "referral_message": "Hi, I noticed the Python opening..."
}"""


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
    """Format prompt with static resumes FIRST and dynamic JD LAST for caching."""
    if not resumes:
        raise ValueError("At least 1 active resume is required for AI evaluation.")
    if len(resumes) > 4:
        raise ValueError(f"Maximum 4 resumes supported, got {len(resumes)}.")

    # Sort resumes deterministically by slot to guarantee identical prefix for caching
    sorted_resumes = sorted(resumes, key=lambda r: r.slot)

    resume_sections: list[str] = []
    for r in sorted_resumes:
        sanitized_resume = sanitize_text(r.raw_markdown)
        resume_sections.append(
            f"--- CANDIDATE RESUME (SLOT {r.slot}: {r.custom_name}) ---\n"
            f"Verified Candidate Experience: {r.years_of_experience:.1f} Years\n"
            f"Resume Content:\n{sanitized_resume}\n"
        )

    resumes_text = "\n".join(resume_sections)

    sanitized_desc = sanitize_text(target.description) or "No description provided."
    company = target.company.strip() if target.company else ""
    company_label = company if company else "Unspecified"

    loc = target.location.strip() if target.location else ""
    location_label = loc if loc else "Unspecified"

    remote_label = "Yes" if target.is_remote else "No"

    return (
        f"### CANDIDATE RESUMES TO EVALUATE ({len(sorted_resumes)} active profiles)\n"
        f"{resumes_text}\n"
        f"### MANDATORY JSON OUTPUT SCHEMA\n"
        f"Respond ONLY with a single JSON object matching this structure with "
        f"concrete evaluation data.\n"
        f"CRITICAL: Do NOT output schemas, type definitions, or '$defs'. Output "
        f"concrete evaluated values matching this format:\n"
        f"{_OUTPUT_SCHEMA_TEMPLATE}\n\n"
        f"### TARGET JOB POSTING TO EVALUATE\n"
        f"- Role: {target.role}\n"
        f"- Company: {company_label}\n"
        f"- Location: {location_label}\n"
        f"- Remote: {remote_label}\n"
        f"- Description:\n{sanitized_desc}"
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


def _normalize_evaluation_data(data: dict[str, Any]) -> dict[str, Any]:
    """Coerce minor LLM field quirks (lists vs strings, key aliases) gracefully."""
    if "evaluations" not in data:
        for key in ("result", "evaluation", "data", "output"):
            nested = data.get(key)
            if isinstance(nested, dict) and "evaluations" in nested:
                data = nested
                break

    evals = data.get("evaluations")
    if isinstance(evals, list):
        for e in evals:
            if isinstance(e, dict) and "years_of_experience" not in e:
                e["years_of_experience"] = 0.0

    rounds = data.get("interview_rounds")
    if isinstance(rounds, list):
        for r in rounds:
            if isinstance(r, dict):
                if "round_name" not in r and "title" in r:
                    r["round_name"] = str(r["title"])
                if isinstance(r.get("focus_areas"), list):
                    r["focus_areas"] = ", ".join(str(x) for x in r["focus_areas"])

    return data


def parse_llm_matching_response(raw_text: str) -> JobMatchEvaluationResult:
    """Parse, extract JSON, and validate LLM output into JobMatchEvaluationResult."""
    clean_json_str = extract_json_from_llm_response(raw_text)
    try:
        data = json.loads(clean_json_str)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON in LLM response: {exc}") from exc

    if isinstance(data, dict):
        data = _normalize_evaluation_data(data)

    try:
        return JobMatchEvaluationResult.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"LLM response violated schema: {exc}") from exc
