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

SYSTEM_PROMPT = """You are an elite hiring committee acting simultaneously as an ATS, \
Senior Technical Recruiter, and pragmatic Engineering Hiring Manager.
Evaluate ONE job description against 1 to 4 candidate resumes simultaneously.

### 4-TIER GATES (Weakest Link Rule: must pass all gates to score >= 70)
0. GATE 0 (Direct Employer Authenticity Check - REJECT CONSULTANCIES/AGENCIES):
   - You MUST inspect the Company Name and Description to verify if the posting comes
     from a genuine direct employer or an intermediary/staffing brokerage.
   - Outright REJECT (score 0 across ALL resumes): If the posting is from a third-party
     recruitment consultancy, staffing agency, placement firm, headhunter, manpower
     agency, contract broker (e.g. Adecco, TeamLease, Randstad, ABC Consultants, Quess),
     or if the employer is masked ("Hiring for client", "Leading MNC client",
     "Confidential", "Client site").
   - PASS: Legitimate direct employers (product tech companies, startups, enterprise
     corporate teams, and direct management/strategy/IT firms like McKinsey, Bain,
     Thoughtworks, TCS, Infosys hiring directly on their own corporate payroll).
1. GATE 1 (ATS): Strict check of mandatory languages, frameworks, and tools.
2. GATE 2 (Recruiter YoE): Audit candidate verified Years of Experience vs JD.
3. GATE 3 (Hiring Manager): Audit depth, ownership, and impact calibrated by level.
   - Dynamic Calibration: Never demand enterprise scale from junior (0-2 YoE)
     candidates; grade juniors on fundamentals, debugging, and shipping autonomy.
   - Startup Advantage & Anti-Pedigree: High-velocity startup ownership and open-
     source work carry equal weight to Big Tech experience.

### SCORING RUBRIC (0-100 integer per resume)
Weights: 40% Tech Stack, 30% YoE & Seniority, 20% Scope, 10% Role Alignment.
- If GATE 0 fails (consultancy/agency): score MUST BE 0 for all resumes,
  `experience_verdict`: "UNDER", and `key_match_summary`:
  "REJECTED: Third-party recruitment consultancy / staffing agency."
- Extract `experience_required_range` (e.g. "1 - 3 Years", "5+ Years", "Not specified").
- Candidate YoE < JD min -> `experience_verdict`: "UNDER", score MUST BE < 70 (35-60).
- Candidate YoE meets/exceeds -> "MEETS" or "EXCEEDS" (eligible for 70-100).
- No YoE stated -> "UNSPECIFIED" (no YoE penalty).

### FAST-EXIT & COMPACT OUTPUT RULES
- Keep per-resume `reasoning` to ONE crisp sentence (<= 22 words).
- If `highest_score < 70` (REJECTED): output `highest_score`, `best_slot`,
  `best_resume_name`, `experience_required_range`, a 1-line `key_match_summary`,
  and per-resume `score`/`experience_verdict`/`reasoning`. Set `matching_skills`,
  `gap_skills`, `top_matching_skills`, `critical_gaps`, `salary_estimate`,
  `interview_prep_topics`, `interview_rounds`, and `referral_message` to empty
  lists/strings.
- If `highest_score >= 70` (APPROVED): populate all fields concisely:
  - `salary_estimate`: exact JD text if stated, else company/location estimate
    (India strictly INR "₹ X - Y LPA", UK strictly GBP "£", US/Global strictly
    USD "$"; never generic "Market Rate").
  - `interview_rounds`: realistic stages for this company and role.
  - `referral_message`: 3-5 sentences (< 90 words), humble engineer-to-engineer
    tone naming what the team builds, 1 concrete parallel, and a casual ask.

### STRICT CONSTRAINTS
- Evaluate ONLY skills/projects explicitly written in each resume; document
  missing tools in gaps.
- Output ONLY a single valid JSON object matching the schema. No fences/prose."""

_OUTPUT_SCHEMA_TEMPLATE = """{
  "evaluations": [
    {
      "slot": 1,
      "custom_name": "Resume Name",
      "years_of_experience": 1.0,
      "score": 85,
      "experience_verdict": "MEETS",
      "matching_skills": ["Python"],
      "gap_skills": ["Docker"],
      "reasoning": "One concise sentence explaining score."
    }
  ],
  "best_slot": 1,
  "best_resume_name": "Resume Name",
  "highest_score": 85,
  "experience_required_range": "1 - 3 Years",
  "key_match_summary": "One-sentence executive summary.",
  "top_matching_skills": ["Python"],
  "critical_gaps": ["Docker"],
  "salary_estimate": "₹ 15 - 22 LPA",
  "interview_prep_topics": ["FastAPI internals"],
  "interview_rounds": [
    {
      "round_number": 1,
      "round_name": "Technical Screen",
      "focus_areas": "Core backend APIs"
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


def build_split_matching_prompt(
    target: JobMatchTarget,
    resumes: Sequence[ResumeDetail],
) -> tuple[str, str]:
    """Return (static_resumes_and_schema_prefix, full_dynamic_job_suffix)."""
    if not resumes:
        raise ValueError("At least 1 active resume is required for AI evaluation.")
    if len(resumes) > 4:
        raise ValueError(f"Maximum 4 resumes supported, got {len(resumes)}.")

    # Sort resumes cleanly by slot so static KV-cache prefix stays byte-identical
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
    static_prefix = (
        f"### CANDIDATE RESUMES TO EVALUATE ({len(sorted_resumes)} active profiles)\n"
        f"{resumes_text}\n"
        f"### MANDATORY JSON OUTPUT SCHEMA\n"
        "Respond ONLY with a single JSON object containing evaluated values "
        "(never '$defs'):\n"
        f"{_OUTPUT_SCHEMA_TEMPLATE}\n\n"
    )

    sanitized_desc = sanitize_text(target.description) or "No description provided."
    company = target.company.strip() if target.company else ""
    company_label = company if company else "Unspecified"
    loc = target.location.strip() if target.location else ""
    location_label = loc if loc else "Unspecified"
    remote_label = "Yes" if target.is_remote else "No"

    dynamic_suffix = (
        f"### TARGET JOB POSTING TO EVALUATE\n"
        f"- Role: {target.role}\n"
        f"- Company: {company_label}\n"
        f"- Location: {location_label}\n"
        f"- Remote: {remote_label}\n"
        f"- Description:\n{sanitized_desc}"
    )
    return static_prefix, dynamic_suffix


def build_matching_user_prompt(
    target: JobMatchTarget,
    resumes: Sequence[ResumeDetail],
) -> str:
    """Format prompt with static resumes FIRST and dynamic JD LAST for caching."""
    static_prefix, dynamic_suffix = build_split_matching_prompt(target, resumes)
    return f"{static_prefix}{dynamic_suffix}"


def extract_json_from_llm_response(raw_text: str) -> str:
    """Extract raw JSON substring from LLM response, stripping fences and chit-chat."""
    if not raw_text or not raw_text.strip():
        raise ValueError("Empty response received from LLM.")

    text = raw_text.strip()

    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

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
