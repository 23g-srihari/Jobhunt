"""SQLite implementation of collection persistence, logging, and AI approved jobs."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ..contracts import DiscoveredJobPosting
from .database import get_connection, init_database

_APPROVED_SELECT = (
    "a.id, a.job_id, r.role, r.company, r.location, r.job_link, "
    "r.direct_job_link, r.date_posted, r.is_remote, r.source, "
    "a.matched_resume_slot, a.matched_resume_name, a.match_score, "
    "a.experience_required_range, a.match_rationale, a.top_matching_skills, "
    "a.critical_gaps, a.salary_estimate, a.interview_prep_topics, "
    "a.interview_rounds_json, a.referral_message, a.all_scores_json, "
    "a.is_applied, a.applied_at, a.created_at"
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


class JobHuntRepository:
    """SQLite data access object for raw jobs, logs, and AI approved jobs."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        init_database(self._db_path)

    @property
    def db_path(self) -> Path:
        """Return the database file path."""
        return self._db_path

    def save_jobs(self, jobs: Sequence[DiscoveredJobPosting]) -> int:
        """Insert jobs into raw_job_hunt; preserve status on duplicate."""
        if not jobs:
            return 0

        query = """
        INSERT INTO raw_job_hunt (
            job_id, source, role, company, location, job_link,
            direct_job_link, date_posted, description, enrichment_status,
            enriched_at, is_remote, collected_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(job_id) DO UPDATE SET
            date_posted = COALESCE(excluded.date_posted, raw_job_hunt.date_posted),
            description = COALESCE(excluded.description, raw_job_hunt.description),
            enrichment_status = CASE
                WHEN raw_job_hunt.enrichment_status = 'ENRICHED' THEN 'ENRICHED'
                ELSE excluded.enrichment_status
            END,
            enriched_at = COALESCE(excluded.enriched_at, raw_job_hunt.enriched_at),
            collected_at = excluded.collected_at;
        """
        rows = [
            (
                j.job_id,
                j.source.value,
                j.role,
                j.company,
                j.location,
                str(j.job_link),
                str(j.direct_job_link) if j.direct_job_link else None,
                j.date_posted.isoformat() if j.date_posted else None,
                j.description,
                "ENRICHED" if j.description else "PENDING",
                j.collected_at.isoformat() if j.description else None,
                1 if j.is_remote else 0,
                j.collected_at.isoformat(),
            )
            for j in jobs
        ]
        with get_connection(self._db_path) as conn:
            conn.executemany(query, rows)
            conn.commit()
        return len(jobs)

    def get_jobs(self, limit: int = 100) -> list[dict[str, object]]:
        """Retrieve recent discovered jobs ordered by collection timestamp."""
        query = """
        SELECT job_id, source, role, company, location, job_link,
               direct_job_link, date_posted, description, enrichment_status,
               enriched_at, is_remote, collected_at
        FROM raw_job_hunt ORDER BY collected_at DESC LIMIT ?;
        """
        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query, (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def update_job_description(
        self,
        job_id: str,
        description: str | None,
        *,
        status: str = "ENRICHED",
    ) -> None:
        """Update job record with enriched description and status."""
        query = """
        UPDATE raw_job_hunt
        SET description = ?, enrichment_status = ?, enriched_at = datetime('now')
        WHERE job_id = ?;
        """
        with get_connection(self._db_path) as conn:
            conn.execute(query, (description, status, job_id))
            conn.commit()

    def save_log(
        self,
        *,
        level: str,
        source: str,
        message: str,
        timestamp: datetime | None = None,
    ) -> None:
        """Record an event into the logs table."""
        event_time = (timestamp or datetime.now(UTC)).isoformat()
        query = (
            "INSERT INTO logs (timestamp, level, source, message) VALUES (?, ?, ?, ?)"
        )
        with get_connection(self._db_path) as conn:
            conn.execute(query, (event_time, level.upper(), source.upper(), message))
            conn.commit()

    def get_recent_logs(self, limit: int = 100) -> list[dict[str, object]]:
        """Retrieve recent logs in reverse chronological order."""
        query = (
            "SELECT id, timestamp, level, source, message FROM logs "
            "ORDER BY id DESC LIMIT ?"
        )
        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query, (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def purge_records_older_than(self, days: int = 20) -> tuple[int, int]:
        """Delete records older than retention threshold (cascades to approved)."""
        job_query = "DELETE FROM raw_job_hunt WHERE collected_at < datetime('now', ?)"
        log_query = "DELETE FROM logs WHERE timestamp < datetime('now', ?)"
        modifier = f"-{days} days"

        with get_connection(self._db_path) as conn:
            job_cursor = conn.execute(job_query, (modifier,))
            purged_jobs = job_cursor.rowcount
            log_cursor = conn.execute(log_query, (modifier,))
            purged_logs = log_cursor.rowcount
            conn.commit()

        return purged_jobs, purged_logs

    def get_pending_description_jobs(
        self,
        limit: int | None = None,
    ) -> list[dict[str, object]]:
        """Return jobs needing full description enrichment."""
        base_query = """
        SELECT job_id, source, role, company, location, job_link,
               direct_job_link, date_posted, is_remote, collected_at
        FROM raw_job_hunt WHERE enrichment_status = 'PENDING'
        ORDER BY collected_at DESC
        """
        params: tuple[object, ...] = (limit,) if limit is not None else ()
        query = f"{base_query} LIMIT ?;" if limit is not None else f"{base_query};"
        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query, params)
            return [dict(row) for row in cursor.fetchall()]

    def get_pending_ai_jobs(
        self,
        limit: int | None = None,
    ) -> list[dict[str, object]]:
        """Return enriched jobs awaiting AI evaluation with meaningful text."""
        base_query = """
        SELECT job_id, role, company, location, description, is_remote,
               date_posted, collected_at
        FROM raw_job_hunt
        WHERE enrichment_status = 'ENRICHED'
          AND ai_status = 'PENDING'
          AND length(description) >= 50
        ORDER BY collected_at DESC
        """
        params: tuple[object, ...] = (limit,) if limit is not None else ()
        query = f"{base_query} LIMIT ?;" if limit is not None else f"{base_query};"
        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query, params)
            return [dict(row) for row in cursor.fetchall()]

    def save_ai_evaluation_result(
        self,
        job_id: str,
        ai_status: str,
        *,
        approved_record: ApprovedJobRecord | None = None,
        ai_score: int | None = None,
        ai_remark: str | None = None,
    ) -> None:
        """Record AI evaluation outcome; insert into ai_approved_jobs if >= 70%."""
        now_iso = datetime.now(UTC).isoformat()
        with get_connection(self._db_path) as conn:
            score = approved_record.score if approved_record else ai_score
            remark = approved_record.rationale if approved_record else ai_remark
            conn.execute(
                """
                UPDATE raw_job_hunt
                SET ai_status = ?, ai_score = ?, ai_remark = ?, ai_evaluated_at = ?
                WHERE job_id = ?;
                """,
                (ai_status, score, remark, now_iso, job_id),
            )

            if ai_status == "APPROVED" and approved_record is not None:
                conn.execute(
                    """
                    INSERT INTO ai_approved_jobs (
                        job_id, matched_resume_slot, matched_resume_name,
                        match_score, experience_required_range, match_rationale,
                        top_matching_skills, critical_gaps, salary_estimate,
                        interview_prep_topics, interview_rounds_json,
                        referral_message, all_scores_json, is_applied, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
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
                        approved_record.matched_slot,
                        approved_record.matched_name,
                        approved_record.score,
                        approved_record.experience_required_range,
                        approved_record.rationale,
                        approved_record.top_matching_skills_json,
                        approved_record.critical_gaps_json,
                        approved_record.salary_estimate,
                        approved_record.interview_prep_topics_json,
                        approved_record.interview_rounds_json,
                        approved_record.referral_message,
                        approved_record.all_scores_json,
                        now_iso,
                    ),
                )
            conn.commit()

    def get_approved_jobs(
        self,
        limit: int = 100,
        offset: int = 0,
        applied_only: bool | None = None,
        min_score: int = 70,
        matched_slot: int | None = None,
    ) -> list[dict[str, object]]:
        """Return joined view of approved jobs for the primary user dashboard."""
        where_clauses = ["a.match_score >= ?"]
        params: list[object] = [min_score]
        if applied_only is True:
            where_clauses.append("a.is_applied = 1")
        elif applied_only is False:
            where_clauses.append("a.is_applied = 0")
        if matched_slot is not None:
            where_clauses.append("a.matched_resume_slot = ?")
            params.append(matched_slot)

        query = f"""
        SELECT {_APPROVED_SELECT} FROM ai_approved_jobs a
        JOIN raw_job_hunt r ON a.job_id = r.job_id
        WHERE {' AND '.join(where_clauses)}
        ORDER BY a.match_score DESC, a.created_at DESC LIMIT ? OFFSET ?;
        """
        params.extend([limit, offset])
        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query, tuple(params))
            return [dict(row) for row in cursor.fetchall()]

    def count_approved_jobs(
        self,
        applied_only: bool | None = None,
        min_score: int = 70,
        matched_slot: int | None = None,
    ) -> int:
        """Count approved jobs matching filter criteria."""
        where_clauses = ["match_score >= ?"]
        params: list[object] = [min_score]
        if applied_only is True:
            where_clauses.append("is_applied = 1")
        elif applied_only is False:
            where_clauses.append("is_applied = 0")
        if matched_slot is not None:
            where_clauses.append("matched_resume_slot = ?")
            params.append(matched_slot)

        where_sql = " AND ".join(where_clauses)
        query = f"SELECT COUNT(*) FROM ai_approved_jobs WHERE {where_sql};"
        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query, tuple(params))
            row = cursor.fetchone()
            return int(row[0]) if row else 0

    def get_approved_job(self, job_id: str) -> dict[str, object] | None:
        """Return full details for a single approved job."""
        query = f"""
        SELECT {_APPROVED_SELECT} FROM ai_approved_jobs a
        JOIN raw_job_hunt r ON a.job_id = r.job_id
        WHERE a.job_id = ?;
        """
        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query, (job_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def toggle_job_applied(self, job_id: str, is_applied: bool) -> bool:
        """Toggle applied status on an approved job."""
        applied_at = datetime.now(UTC).isoformat() if is_applied else None
        query = """
        UPDATE ai_approved_jobs SET is_applied = ?, applied_at = ? WHERE job_id = ?;
        """
        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query, (1 if is_applied else 0, applied_at, job_id))
            conn.commit()
            return cursor.rowcount > 0
