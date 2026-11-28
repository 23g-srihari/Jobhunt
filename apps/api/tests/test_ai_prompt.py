"""Exhaustive tests for prompt formatting, input sanitization, and JSON parsing."""

import json
from datetime import UTC, datetime

import pytest

from jobhunt_api.modules.matching.contracts import (
    ExperienceVerdict,
    JobMatchTarget,
)
from jobhunt_api.modules.matching.prompt import (
    SYSTEM_PROMPT,
    build_matching_user_prompt,
    extract_json_from_llm_response,
    parse_llm_matching_response,
    sanitize_text,
)
from jobhunt_api.modules.resumes import ResumeDetail


def _sample_target(
    desc: str = "We need a Senior Python Engineer with 3+ years experience.",
    company: str = "TechCorp",
    location: str = "Bengaluru, India",
    is_remote: bool = False,
) -> JobMatchTarget:
    return JobMatchTarget(
        job_id="test-job-123",
        role="Senior Python Engineer",
        company=company,
        location=location,
        description=desc,
        is_remote=is_remote,
        date_posted="2026-11-20",
    )


def _sample_resume(
    slot: int = 1,
    name: str = "Backend Specialist",
    yoe: float = 3.5,
    md: str = "# John Doe\nExpert in Python, FastAPI, and PostgreSQL.",
) -> ResumeDetail:
    now_iso = datetime.now(UTC).isoformat()
    return ResumeDetail(
        slot=slot,
        custom_name=name,
        file_name=f"resume_{slot}.md",
        years_of_experience=yoe,
        char_count=len(md),
        raw_markdown=md,
        created_at=now_iso,
        updated_at=now_iso,
    )


def _sample_valid_json_dict() -> dict[str, object]:
    return {
        "evaluations": [
            {
                "slot": 1,
                "custom_name": "Backend Specialist",
                "years_of_experience": 3.5,
                "score": 88,
                "experience_verdict": "MEETS",
                "matching_skills": ["Python", "FastAPI", "PostgreSQL"],
                "gap_skills": ["Kubernetes"],
                "reasoning": "Strong match for backend core requirements.",
            }
        ],
        "best_slot": 1,
        "best_resume_name": "Backend Specialist",
        "highest_score": 88,
        "experience_required_range": "3 - 5 Years",
        "key_match_summary": "Candidate meets requirements with deep FastAPI skills.",
        "top_matching_skills": ["Python", "FastAPI", "PostgreSQL"],
        "critical_gaps": ["Kubernetes"],
        "salary_estimate": "₹ 20 - 28 LPA",
        "interview_prep_topics": ["AsyncIO concurrency", "Postgres indexing"],
        "interview_rounds": [
            {
                "round_number": 1,
                "round_name": "Technical Screen",
                "focus_areas": "Python internals, OOP, REST APIs",
            }
        ],
        "referral_message": "Hi, I noticed the Senior Python opening...",
    }


# ============================================================================
# 1. Sanitization & Pre-Processing Tests
# ============================================================================


def test_sanitize_text_strips_html_and_unescapes_entities() -> None:
    raw = (
        "<p>Looking for a <b>Python</b> engineer "
        "&amp; fast learner!<br/>Contact us.</p>"
    )
    cleaned = sanitize_text(raw)
    assert "<p>" not in cleaned
    assert "<b>" not in cleaned
    assert "&amp;" not in cleaned
    assert "&" in cleaned
    assert "Python engineer & fast learner!" in cleaned


def test_sanitize_text_handles_empty_and_whitespace() -> None:
    assert sanitize_text("") == ""
    assert sanitize_text("   \n\n  \t ") == ""


def test_sanitize_text_preserves_full_content_no_truncation() -> None:
    long_desc = "Word " * 5000  # 25,000 characters
    cleaned = sanitize_text(long_desc)
    assert len(cleaned.split()) == 5000


# ============================================================================
# 2. Prompt Formatting & Guard Tests
# ============================================================================


def test_build_matching_user_prompt_raises_on_zero_resumes() -> None:
    target = _sample_target()
    with pytest.raises(ValueError, match="At least 1 active resume is required"):
        build_matching_user_prompt(target, [])


def test_build_matching_user_prompt_raises_on_more_than_four_resumes() -> None:
    target = _sample_target()
    resumes = [_sample_resume(slot=i, name=f"R{i}") for i in range(1, 5)]
    now_iso = datetime.now(UTC).isoformat()
    extra_resume = ResumeDetail(
        slot=1,
        custom_name="R5",
        file_name="r5.md",
        years_of_experience=2.0,
        char_count=10,
        raw_markdown="# R5",
        created_at=now_iso,
        updated_at=now_iso,
    )
    with pytest.raises(ValueError, match="Maximum 4 resumes supported"):
        build_matching_user_prompt(target, [*resumes, extra_resume])


def test_build_matching_user_prompt_includes_all_metadata_and_yoe_badges() -> None:
    target = _sample_target(company="Acme Corp", location="Bengaluru", is_remote=True)
    resumes = [
        _sample_resume(slot=2, name="Senior Backend", yoe=4.0),
        _sample_resume(slot=1, name="AI Engineer", yoe=1.5),
    ]
    prompt = build_matching_user_prompt(target, resumes)

    resume_pos = prompt.find("### CANDIDATE RESUMES TO EVALUATE")
    schema_pos = prompt.find("### MANDATORY JSON OUTPUT SCHEMA")
    job_pos = prompt.find("### TARGET JOB POSTING TO EVALUATE")

    err = "Prefix must be Resumes + Schema, suffix must be Job"
    assert resume_pos < schema_pos < job_pos, err

    slot1_pos = prompt.find("SLOT 1: AI Engineer")
    slot2_pos = prompt.find("SLOT 2: Senior Backend")
    assert slot1_pos < slot2_pos, "Resumes must be deterministically sorted by slot"

    assert "Role: Senior Python Engineer" in prompt
    assert "Company: Acme Corp" in prompt
    assert "Location: Bengaluru" in prompt
    assert "Remote: Yes" in prompt
    assert "Verified Candidate Experience: 1.5 Years" in prompt
    assert "Verified Candidate Experience: 4.0 Years" in prompt


def test_build_matching_user_prompt_normalizes_unspecified_fields() -> None:
    target = _sample_target(company="", location="  ", is_remote=False)
    prompt = build_matching_user_prompt(target, [_sample_resume()])
    assert "Company: Unspecified" in prompt
    assert "Location: Unspecified" in prompt
    assert "Remote: No" in prompt


def test_system_prompt_defines_gate_zero_consultancy_rejection() -> None:
    """System prompt explicitly instructs Gate 0 consultancy and agency rejection."""
    assert "GATE 0 (Direct Employer Authenticity Check" in SYSTEM_PROMPT
    assert "Outright REJECT (score 0 across ALL resumes)" in SYSTEM_PROMPT
    assert "recruitment consultancy, staffing agency" in SYSTEM_PROMPT
    assert "PASS: Legitimate direct employers" in SYSTEM_PROMPT


# ============================================================================
# 3. JSON Extraction from LLM Text Tests
# ============================================================================


def test_extract_json_from_clean_json_string() -> None:
    raw = '{"score": 85, "verdict": "MEETS"}'
    assert extract_json_from_llm_response(raw) == '{"score": 85, "verdict": "MEETS"}'


def test_extract_json_strips_markdown_code_fences() -> None:
    raw = '```json\n{\n  "score": 85\n}\n```'
    assert extract_json_from_llm_response(raw) == '{\n  "score": 85\n}'


def test_extract_json_strips_chitchat_and_surrounding_prose() -> None:
    raw = (
        "Here is the evaluation result for the candidate:\n\n"
        "```json\n"
        '{"highest_score": 92}\n'
        "```\n\n"
        "I hope this helps with your recruitment decision!"
    )
    assert extract_json_from_llm_response(raw) == '{"highest_score": 92}'


def test_extract_json_raises_on_empty_or_no_braces() -> None:
    with pytest.raises(ValueError, match="Empty response"):
        extract_json_from_llm_response("")

    with pytest.raises(ValueError, match="No valid JSON"):
        extract_json_from_llm_response("Sorry, I cannot evaluate this job.")


# ============================================================================
# 4. End-to-End Response Parsing & Validation Tests
# ============================================================================


def test_parse_llm_matching_response_valid() -> None:
    data = _sample_valid_json_dict()
    raw_text = f"```json\n{json.dumps(data, indent=2)}\n```"

    result = parse_llm_matching_response(raw_text)
    assert result.highest_score == 88
    assert result.best_resume_name == "Backend Specialist"
    assert result.experience_required_range == "3 - 5 Years"
    assert result.salary_estimate == "₹ 20 - 28 LPA"
    assert len(result.evaluations) == 1
    assert result.evaluations[0].experience_verdict == ExperienceVerdict.MEETS


def test_parse_llm_matching_response_handles_gate_zero_consultancy_rejection() -> None:
    """Gate 0 agency rejection outputs valid 0-score compact result."""
    rejection_json = """{
      "evaluations": [
        {
          "slot": 1,
          "custom_name": "SDE1 Python",
          "years_of_experience": 1.0,
          "score": 0,
          "experience_verdict": "UNDER",
          "matching_skills": [],
          "gap_skills": [],
          "reasoning": "Rejected: Third-party staffing consultancy."
        }
      ],
      "best_slot": 1,
      "best_resume_name": "SDE1 Python",
      "highest_score": 0,
      "experience_required_range": "Not specified",
      "key_match_summary": "REJECTED: ABC Placement is a recruitment agency.",
      "top_matching_skills": [],
      "critical_gaps": [],
      "salary_estimate": "",
      "interview_prep_topics": [],
      "interview_rounds": [],
      "referral_message": ""
    }"""
    result = parse_llm_matching_response(rejection_json)
    assert result.highest_score == 0
    assert result.evaluations[0].score == 0
    assert result.evaluations[0].experience_verdict == ExperienceVerdict.UNDER
    assert "recruitment agency" in result.key_match_summary
    assert result.salary_estimate == ""
    assert result.interview_rounds == []


def test_parse_llm_matching_response_rejects_out_of_range_scores() -> None:
    data = _sample_valid_json_dict()
    data["highest_score"] = 150  # Over 100!
    raw = json.dumps(data)

    with pytest.raises(ValueError, match="LLM response violated schema"):
        parse_llm_matching_response(raw)

    data["highest_score"] = -10  # Negative!
    raw = json.dumps(data)
    with pytest.raises(ValueError, match="LLM response violated schema"):
        parse_llm_matching_response(raw)


def test_parse_llm_matching_response_raises_on_malformed_truncated_json() -> None:
    truncated_no_closing_brace = '{"evaluations": [{"slot": 1, "score": 85'
    with pytest.raises(ValueError, match="No valid JSON object structure found"):
        parse_llm_matching_response(truncated_no_closing_brace)

    truncated_with_closing_brace = '{"evaluations": [{"slot": 1, "score": }]'
    with pytest.raises(ValueError, match="Malformed JSON"):
        parse_llm_matching_response(truncated_with_closing_brace)
