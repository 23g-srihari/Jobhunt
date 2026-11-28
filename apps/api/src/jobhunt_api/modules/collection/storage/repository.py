"""SQLite implementation of collection persistence, logging, and AI approved jobs."""

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from ..contracts import DiscoveredJobPosting
from .approved_jobs import (
    ApprovedJobFilter,
    ApprovedJobRecord,
    count_filtered_approved_jobs,
    fetch_approved_job,
    fetch_approved_jobs,
    fetch_matching_telemetry,
    set_job_applied,
    set_job_notes,
    set_job_stage,
    upsert_approved_record,
)
from .code_red import (
    CodeRedStatus,
    activate_code_red_state,
    clear_code_red_state,
    fetch_code_red_status,
)
from .database import get_connection, init_database
from .notifications import (
    NOTIFICATION_RETENTION_DAYS,
    NotificationInput,
    NotificationRecord,
    clear_all_notifications,
    fetch_notifications,
    insert_notification,
    purge_expired_notifications_in_conn,
    remove_notification,
    set_all_notifications_read,
    set_notification_read,
)
from .token_usage import (
    TokenUsageBreakdown,
    TokenUsageEntry,
    fetch_token_usage_breakdown,
    insert_token_usage,
)

__all__ = [
    "NOTIFICATION_RETENTION_DAYS",
    "ApprovedJobFilter",
    "ApprovedJobRecord",
    "CodeRedStatus",
    "JobHuntRepository",
    "NotificationInput",
    "NotificationRecord",
    "TokenUsageBreakdown",
    "TokenUsageEntry",
]


class JobHuntRepository:
    """SQLite data access object for jobs, logs, notifications, and AI approvals."""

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
        query = (
            "SELECT job_id, source, role, company, location, job_link, "
            "direct_job_link, date_posted, description, enrichment_status, "
            "enriched_at, is_remote, collected_at "
            "FROM raw_job_hunt ORDER BY collected_at DESC LIMIT ?;"
        )
        with get_connection(self._db_path) as conn:
            return [dict(row) for row in conn.execute(query, (limit,)).fetchall()]

    def update_job_description(
        self, job_id: str, description: str | None, *, status: str = "ENRICHED"
    ) -> None:
        """Update job record with enriched description and status."""
        query = (
            "UPDATE raw_job_hunt "
            "SET description = ?, enrichment_status = ?, enriched_at = datetime('now') "
            "WHERE job_id = ?;"
        )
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
            "SELECT id, timestamp, level, source, message "
            "FROM logs ORDER BY id DESC LIMIT ?"
        )
        with get_connection(self._db_path) as conn:
            return [dict(row) for row in conn.execute(query, (limit,)).fetchall()]

    def purge_records_older_than(self, days: int = 20) -> tuple[int, int]:
        """Delete jobs/logs older than days and notifications older than 7 days."""
        job_q = (
            "DELETE FROM raw_job_hunt "
            "WHERE julianday(collected_at) < julianday('now', ?)"
        )
        log_q = "DELETE FROM logs WHERE julianday(timestamp) < julianday('now', ?)"
        modifier = f"-{days} days"
        with get_connection(self._db_path) as conn:
            purged_jobs = conn.execute(job_q, (modifier,)).rowcount
            purged_logs = conn.execute(log_q, (modifier,)).rowcount
            purge_expired_notifications_in_conn(conn, days=NOTIFICATION_RETENTION_DAYS)
            conn.commit()
        return purged_jobs, purged_logs

    def add_notification(self, entry: NotificationInput) -> NotificationRecord | None:
        """Persist a notification, returning None when skipped by dedupe_key."""
        return insert_notification(self._db_path, entry)

    def list_notifications(
        self, limit: int = 50
    ) -> tuple[list[NotificationRecord], int]:
        """Auto-purge expired notifications and return items plus unread count."""
        return fetch_notifications(self._db_path, limit=limit)

    def mark_notification_read(self, notification_id: str) -> bool:
        """Mark one notification as read."""
        return set_notification_read(self._db_path, notification_id)

    def mark_all_notifications_read(self) -> int:
        """Mark all unread notifications as read."""
        return set_all_notifications_read(self._db_path)

    def delete_notification(self, notification_id: str) -> bool:
        """Delete one notification by ID."""
        return remove_notification(self._db_path, notification_id)

    def clear_notifications(self) -> int:
        """Delete all notifications."""
        return clear_all_notifications(self._db_path)

    def get_code_red_status(self) -> CodeRedStatus:
        """Return current Code Red scraper failure alert state."""
        return fetch_code_red_status(self._db_path)

    def trigger_code_red(
        self, *, title: str, message: str, sources: tuple[str, ...] = ()
    ) -> CodeRedStatus:
        """Persist an active Code Red scraper failure alert."""
        return activate_code_red_state(
            self._db_path, title=title, message=message, sources=sources
        )

    def acknowledge_code_red(self) -> CodeRedStatus:
        """Clear and acknowledge the active Code Red alert."""
        return clear_code_red_state(self._db_path)

    def get_pending_description_jobs(
        self, limit: int | None = None
    ) -> list[dict[str, object]]:
        """Return jobs needing full description enrichment."""
        base_query = (
            "SELECT job_id, source, role, company, location, job_link, "
            "direct_job_link, date_posted, is_remote, collected_at "
            "FROM raw_job_hunt WHERE enrichment_status = 'PENDING' "
            "ORDER BY collected_at DESC"
        )
        return self._run_optional_limit_query(base_query, limit)

    def get_pending_ai_jobs(self, limit: int | None = None) -> list[dict[str, object]]:
        """Return enriched jobs awaiting AI evaluation with meaningful text."""
        base_query = (
            "SELECT job_id, role, company, location, description, is_remote, "
            "date_posted, collected_at FROM raw_job_hunt "
            "WHERE enrichment_status = 'ENRICHED' AND ai_status = 'PENDING' "
            "AND length(description) >= 50 ORDER BY collected_at DESC"
        )
        return self._run_optional_limit_query(base_query, limit)

    def _run_optional_limit_query(
        self, base_query: str, limit: int | None
    ) -> list[dict[str, object]]:
        params: tuple[object, ...] = (limit,) if limit is not None else ()
        query = f"{base_query} LIMIT ?;" if limit is not None else f"{base_query};"
        with get_connection(self._db_path) as conn:
            return [dict(row) for row in conn.execute(query, params).fetchall()]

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
                "UPDATE raw_job_hunt SET ai_status = ?, ai_score = ?, ai_remark = ?, "
                "ai_evaluated_at = ? WHERE job_id = ?;",
                (ai_status, score, remark, now_iso, job_id),
            )
            if ai_status == "APPROVED" and approved_record is not None:
                upsert_approved_record(conn, job_id, approved_record, now_iso)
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
        filters = ApprovedJobFilter(
            limit=limit,
            offset=offset,
            applied_only=applied_only,
            min_score=min_score,
            matched_slot=matched_slot,
        )
        return fetch_approved_jobs(self._db_path, filters)

    def query_approved_jobs(
        self, filters: ApprovedJobFilter
    ) -> list[dict[str, object]]:
        """Return joined view of approved jobs using structured filters."""
        return fetch_approved_jobs(self._db_path, filters)

    def count_approved_jobs(
        self,
        applied_only: bool | None = None,
        min_score: int = 70,
        matched_slot: int | None = None,
    ) -> int:
        """Count approved jobs matching filter criteria."""
        filters = ApprovedJobFilter(
            applied_only=applied_only, min_score=min_score, matched_slot=matched_slot
        )
        return count_filtered_approved_jobs(self._db_path, filters)

    def count_filtered_approved_jobs(self, filters: ApprovedJobFilter) -> int:
        """Count approved jobs using structured filters."""
        return count_filtered_approved_jobs(self._db_path, filters)

    def get_approved_job(self, job_id: str) -> dict[str, object] | None:
        """Return full details for a single approved job."""
        return fetch_approved_job(self._db_path, job_id)

    def get_matching_telemetry(self, match_threshold: int = 70) -> dict[str, int]:
        """Return aggregate raw job count and approved pipeline telemetry."""
        return fetch_matching_telemetry(self._db_path, match_threshold)

    def toggle_job_applied(self, job_id: str, is_applied: bool) -> bool:
        """Toggle applied status on an approved job."""
        return set_job_applied(self._db_path, job_id, is_applied)

    def update_job_stage(self, job_id: str, stage: str) -> dict[str, object] | None:
        """Update manual pipeline stage on an approved job."""
        return set_job_stage(self._db_path, job_id, stage)

    def update_job_notes(self, job_id: str, notes: str) -> bool:
        """Persist user notes for an approved job."""
        return set_job_notes(self._db_path, job_id, notes)

    def record_token_usage(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float = 0.0,
        cached_tokens: int = 0,
    ) -> None:
        """Record one OpenRouter evaluation's tokens, cache hits, and USD cost."""
        entry = TokenUsageEntry(
            model, input_tokens, output_tokens, cost_usd, cached_tokens
        )
        insert_token_usage(self._db_path, entry)

    def get_token_usage(self) -> TokenUsageBreakdown:
        """Return daily, monthly, yearly, and all-time AI token counts."""
        return fetch_token_usage_breakdown(self._db_path)
