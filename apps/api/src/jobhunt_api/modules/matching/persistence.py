"""Persistence helper translating AI evaluation results into repository records."""

import json

from ..collection.storage.repository import ApprovedJobRecord, JobHuntRepository
from .contracts import JobMatchEvaluationResult


def build_approved_job_record(
    result: JobMatchEvaluationResult,
) -> ApprovedJobRecord:
    """Serialize validated AI match output into a SQLite ApprovedJobRecord."""
    return ApprovedJobRecord(
        matched_slot=result.best_slot,
        matched_name=result.best_resume_name,
        score=result.highest_score,
        rationale=result.key_match_summary,
        all_scores_json=json.dumps([e.model_dump() for e in result.evaluations]),
        experience_required_range=result.experience_required_range,
        top_matching_skills_json=json.dumps(result.top_matching_skills),
        critical_gaps_json=json.dumps(result.critical_gaps),
        salary_estimate=result.salary_estimate,
        interview_prep_topics_json=json.dumps(result.interview_prep_topics),
        interview_rounds_json=json.dumps(
            [r.model_dump() for r in result.interview_rounds]
        ),
        referral_message=result.referral_message,
    )


def save_match_evaluation(
    repo: JobHuntRepository,
    job_id: str,
    result: JobMatchEvaluationResult,
    threshold: int,
) -> str:
    """Persist APPROVED or REJECTED evaluation status and return outcome label."""
    if result.highest_score >= threshold:
        record = build_approved_job_record(result)
        repo.save_ai_evaluation_result(
            job_id=job_id, ai_status="APPROVED", approved_record=record
        )
        return "APPROVED"

    repo.save_ai_evaluation_result(
        job_id=job_id,
        ai_status="REJECTED",
        ai_score=result.highest_score,
        ai_remark=result.key_match_summary,
    )
    return "REJECTED"
