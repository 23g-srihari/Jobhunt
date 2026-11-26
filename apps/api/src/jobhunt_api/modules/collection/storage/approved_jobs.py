"""SQLite persistence helpers for AI approved jobs and pipeline stages."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .database import get_connection

VALID_PIPELINE_STAGES: frozenset[str] = frozenset(
    {
        "TAILORED",
        "APPLIED",
        "SCREENING",
        "TECHNICAL",
        "ACCEPTED",
        "GHOSTED",
        "REJECTED",
    }
)

APPROVED_SELECT = (
    "a.id, a.job_id, r.role, r.company, r.location, r.job_link, "
    "r.direct_job_link, r.date_posted, r.is_remote, r.source, r.description, "
    "r.collected_at, a.matched_resume_slot, a.matched_resume_name, a.match_score, "
    "a.experience_required_range, a.match_rationale, a.top_matching_skills, "
    "a.critical_gaps, a.salary_estimate, a.interview_prep_topics, "
    "a.interview_rounds_json, a.referral_message, a.all_scores_json, "
    "a.pipeline_stage, a.user_notes, a.is_applied, a.applied_at, a.created_at"
)


@dataclass(frozen=True, slots=True)
class ApprovedJobRecord:
    """Evaluation data required to insert an approved job."""

    matched_slot: int
    matched_name: str
    score: int
    rationale: str
    all_scores_json: str
    experience_required_range: str = "Not specified"
    top_matching_skills_json: str = "[]"
    critical_gaps_json: str = "[]"
    salary_estimate: str = "Market Rate (Location not specified)"
    interview_prep_topics_json: str = "[]"
    interview_rounds_json: str = "[]"
    referral_message: str = ""


@dataclass(frozen=True, slots=True)
class ApprovedJobFilter:
    """Query criteria for filtering and paginating approved jobs."""

    limit: int = 100
    offset: int = 0
    applied_only: bool | None = None
    min_score: int = 70
    matched_slot: int | None = None
    pipeline_stage: str | None = None


def _build_where(
    filters: ApprovedJobFilter, prefix: str = ""
) -> tuple[str, list[object]]:
    """Build parameterized SQL WHERE clause for approved job queries."""
    col = f"{prefix}." if prefix else ""
    clauses = [f"{col}match_score >= ?"]
    params: list[object] = [filters.min_score]
    if filters.applied_only is True:
        clauses.append(f"{col}is_applied = 1")
    elif filters.applied_only is False:
        clauses.append(f"{col}is_applied = 0")
    if filters.matched_slot is not None:
        clauses.append(f"{col}matched_resume_slot = ?")
        params.append(filters.matched_slot)
    if filters.pipeline_stage is not None:
        clauses.append(f"{col}pipeline_stage = ?")
        params.append(filters.pipeline_stage)
    return " AND ".join(clauses), params


def upsert_approved_record(
    conn: sqlite3.Connection,
    job_id: str,
    record: ApprovedJobRecord,
    now_iso: str,
) -> None:
    """Insert approved job defaulting to TAILORED; preserve manual stage on conflict."""
    conn.execute(
        """
        INSERT INTO ai_approved_jobs (
            job_id, matched_resume_slot, matched_resume_name,
            match_score, experience_required_range, match_rationale,
            top_matching_skills, critical_gaps, salary_estimate,
            interview_prep_topics, interview_rounds_json,
            referral_message, all_scores_json, pipeline_stage,
            is_applied, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'TAILORED', 0, ?)
        ON CONFLICT(job_id) DO UPDATE SET
            matched_resume_slot = excluded.matched_resume_slot,
            matched_resume_name = excluded.matched_resume_name,
            match_score = excluded.match_score,
            experience_required_range = excluded.experience_required_range,
            match_rationale = excluded.match_rationale,
            top_matching_skills = excluded.top_matching_skills,
            critical_gaps = excluded.critical_gaps,
            salary_estimate = excluded.salary_estimate,
            interview_prep_topics = excluded.interview_prep_topics,
            interview_rounds_json = excluded.interview_rounds_json,
            referral_message = excluded.referral_message,
            all_scores_json = excluded.all_scores_json;
        """,
        (
            job_id,
            record.matched_slot,
            record.matched_name,
            record.score,
            record.experience_required_range,
            record.rationale,
            record.top_matching_skills_json,
            record.critical_gaps_json,
            record.salary_estimate,
            record.interview_prep_topics_json,
            record.interview_rounds_json,
            record.referral_message,
            record.all_scores_json,
            now_iso,
        ),
    )


def fetch_approved_jobs(
    db_path: Path, filters: ApprovedJobFilter
) -> list[dict[str, object]]:
    """Return joined view of approved jobs matching filter criteria."""
    where_sql, params = _build_where(filters, prefix="a")
    query = f"""
    SELECT {APPROVED_SELECT} FROM ai_approved_jobs a
    JOIN raw_job_hunt r ON a.job_id = r.job_id
    WHERE {where_sql}
    ORDER BY a.match_score DESC, a.created_at DESC LIMIT ? OFFSET ?;
    """
    params.extend([filters.limit, filters.offset])
    with get_connection(db_path) as conn:
        cursor = conn.execute(query, tuple(params))
        return [dict(row) for row in cursor.fetchall()]


def count_filtered_approved_jobs(db_path: Path, filters: ApprovedJobFilter) -> int:
    """Count approved jobs matching filter criteria."""
    where_sql, params = _build_where(filters)
    query = f"SELECT COUNT(*) FROM ai_approved_jobs WHERE {where_sql};"
    with get_connection(db_path) as conn:
        cursor = conn.execute(query, tuple(params))
        row = cursor.fetchone()
        return int(row[0]) if row else 0


def fetch_approved_job(db_path: Path, job_id: str) -> dict[str, object] | None:
    """Return full details for a single approved job."""
    query = f"""
    SELECT {APPROVED_SELECT} FROM ai_approved_jobs a
    JOIN raw_job_hunt r ON a.job_id = r.job_id
    WHERE a.job_id = ?;
    """
    with get_connection(db_path) as conn:
        cursor = conn.execute(query, (job_id,))
        row = cursor.fetchone()
        return dict(row) if row else None


def fetch_matching_telemetry(db_path: Path, match_threshold: int) -> dict[str, int]:
    """Return aggregate raw job count and approved pipeline telemetry."""
    with get_connection(db_path) as conn:
        raw_row = conn.execute("SELECT COUNT(*) FROM raw_job_hunt;").fetchone()
        agg_row = conn.execute(
            """
            SELECT
                COUNT(*) AS approved_jobs_total,
                COALESCE(SUM(match_score >= ?), 0) AS high_quality_count,
                COALESCE(SUM(pipeline_stage = 'TAILORED'), 0) AS tailored_count,
                COALESCE(SUM(pipeline_stage != 'TAILORED'), 0) AS applied_count,
                COALESCE(
                    SUM(pipeline_stage IN ('SCREENING', 'TECHNICAL')), 0
                ) AS interviews_count,
                COALESCE(SUM(pipeline_stage = 'ACCEPTED'), 0) AS accepted_count,
                COALESCE(SUM(pipeline_stage = 'REJECTED'), 0) AS rejected_count,
                COALESCE(SUM(pipeline_stage = 'GHOSTED'), 0) AS ghosted_count
            FROM ai_approved_jobs;
            """,
            (match_threshold,),
        ).fetchone()
    return {
        "raw_jobs_found": int(raw_row[0]) if raw_row else 0,
        "approved_jobs_total": int(agg_row["approved_jobs_total"]) if agg_row else 0,
        "high_quality_count": int(agg_row["high_quality_count"]) if agg_row else 0,
        "tailored_count": int(agg_row["tailored_count"]) if agg_row else 0,
        "applied_count": int(agg_row["applied_count"]) if agg_row else 0,
        "interviews_count": int(agg_row["interviews_count"]) if agg_row else 0,
        "accepted_count": int(agg_row["accepted_count"]) if agg_row else 0,
        "rejected_count": int(agg_row["rejected_count"]) if agg_row else 0,
        "ghosted_count": int(agg_row["ghosted_count"]) if agg_row else 0,
    }


def set_job_applied(db_path: Path, job_id: str, is_applied: bool) -> bool:
    """Toggle applied status and sync pipeline_stage cleanly."""
    now_iso = datetime.now(UTC).isoformat()
    if is_applied:
        query = """
        UPDATE ai_approved_jobs
        SET is_applied = 1,
            applied_at = COALESCE(applied_at, ?),
            pipeline_stage = CASE
                WHEN pipeline_stage = 'TAILORED' THEN 'APPLIED'
                ELSE pipeline_stage
            END
        WHERE job_id = ?;
        """
        params: tuple[object, ...] = (now_iso, job_id)
    else:
        query = """
        UPDATE ai_approved_jobs
        SET is_applied = 0, applied_at = NULL, pipeline_stage = 'TAILORED'
        WHERE job_id = ?;
        """
        params = (job_id,)
    with get_connection(db_path) as conn:
        cursor = conn.execute(query, params)
        conn.commit()
        return cursor.rowcount > 0


def set_job_stage(db_path: Path, job_id: str, stage: str) -> dict[str, object] | None:
    """Update manual pipeline stage on an approved job and sync applied state."""
    normalized = stage.strip().upper()
    if normalized not in VALID_PIPELINE_STAGES:
        raise ValueError(f"Invalid pipeline stage: {stage}")

    now_iso = datetime.now(UTC).isoformat()
    if normalized == "TAILORED":
        query = """
        UPDATE ai_approved_jobs
        SET pipeline_stage = 'TAILORED', is_applied = 0, applied_at = NULL
        WHERE job_id = ?;
        """
        params: tuple[object, ...] = (job_id,)
    else:
        query = """
        UPDATE ai_approved_jobs
        SET pipeline_stage = ?, is_applied = 1, applied_at = COALESCE(applied_at, ?)
        WHERE job_id = ?;
        """
        params = (normalized, now_iso, job_id)

    with get_connection(db_path) as conn:
        cursor = conn.execute(query, params)
        conn.commit()
        if cursor.rowcount == 0:
            return None
    return fetch_approved_job(db_path, job_id)


def set_job_notes(db_path: Path, job_id: str, notes: str) -> bool:
    """Persist user interview or application notes for an approved job."""
    query = "UPDATE ai_approved_jobs SET user_notes = ? WHERE job_id = ?;"
    with get_connection(db_path) as conn:
        cursor = conn.execute(query, (notes, job_id))
        conn.commit()
        return cursor.rowcount > 0
