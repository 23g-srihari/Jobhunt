"""SQLite implementation of collection persistence and logging."""

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from ..contracts import DiscoveredJobPosting
from .database import get_connection, init_database


class JobHuntRepository:
    """SQLite data access object for raw job postings and system logs."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        init_database(self._db_path)

    @property
    def db_path(self) -> Path:
        """Return the database file path."""
        return self._db_path

    def save_jobs(self, jobs: Sequence[DiscoveredJobPosting]) -> int:
        """Insert jobs into raw_job_hunt; preserve enrichment status on duplicate."""
        if not jobs:
            return 0

        query = """
        INSERT INTO raw_job_hunt (
            job_id, source, role, company, location,
            job_link, direct_job_link, date_posted, description,
            enrichment_status, enriched_at, is_remote, collected_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(job_id) DO UPDATE SET
            collected_at = excluded.collected_at,
            description = COALESCE(raw_job_hunt.description, excluded.description),
            enrichment_status = CASE
                WHEN excluded.description IS NOT NULL AND excluded.description != ''
                    THEN 'ENRICHED'
                ELSE raw_job_hunt.enrichment_status
            END,
            enriched_at = CASE
                WHEN excluded.description IS NOT NULL AND excluded.description != ''
                    THEN excluded.enriched_at
                ELSE raw_job_hunt.enriched_at
            END;
        """
        rows = []
        for job in jobs:
            has_desc = bool(job.description and job.description.strip())
            status = "ENRICHED" if has_desc else "PENDING"
            enriched_at = job.collected_at.isoformat() if has_desc else None
            rows.append(
                (
                    job.job_id,
                    job.source.value,
                    job.role,
                    job.company,
                    job.location,
                    str(job.job_link),
                    str(job.direct_job_link) if job.direct_job_link else None,
                    job.date_posted.isoformat() if job.date_posted else None,
                    job.description,
                    status,
                    enriched_at,
                    1 if job.is_remote else 0,
                    job.collected_at.isoformat(),
                )
            )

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
        FROM raw_job_hunt ORDER BY collected_at DESC LIMIT ?
        """
        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query, (limit,))
            return [dict(row) for row in cursor.fetchall()]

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
        """Delete jobs and logs older than the retention threshold."""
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
        FROM raw_job_hunt
        WHERE enrichment_status = 'PENDING'
        ORDER BY collected_at DESC
        """
        if limit is not None:
            query = f"{base_query} LIMIT ?;"
            params: tuple[object, ...] = (limit,)
        else:
            query = f"{base_query};"
            params = ()

        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query, params)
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
        SET description = ?,
            enrichment_status = ?,
            enriched_at = datetime('now')
        WHERE job_id = ?;
        """
        with get_connection(self._db_path) as conn:
            conn.execute(query, (description, status, job_id))
            conn.commit()
