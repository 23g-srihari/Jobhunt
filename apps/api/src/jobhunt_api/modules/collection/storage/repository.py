"""Repository for raw jobs, live crawl logs, and resume embeddings."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from ..contracts import DiscoveredJobPosting
from .database import get_connection, init_database


class JobHuntRepository:
    """Perform durable operations against the jobhunt SQLite database."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        init_database(self._db_path)

    @property
    def db_path(self) -> Path:
        """Return the database file path."""
        return self._db_path

    def save_jobs(self, jobs: Sequence[DiscoveredJobPosting]) -> int:
        """Insert jobs into raw_job_hunt; preserve matching & sync on duplicate."""
        if not jobs:
            return 0

        query = """
        INSERT INTO raw_job_hunt (
            job_id, source, role, company, location,
            job_link, direct_job_link, date_posted, description,
            is_remote, collected_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(job_id) DO UPDATE SET
            collected_at = excluded.collected_at;
        """
        rows = [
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
                1 if job.is_remote else 0,
                job.collected_at.isoformat(),
            )
            for job in jobs
        ]
        with get_connection(self._db_path) as conn:
            conn.executemany(query, rows)
            conn.commit()
        return len(jobs)

    def get_jobs(self, limit: int = 100) -> list[dict[str, object]]:
        """Retrieve recent discovered jobs ordered by collection timestamp."""
        query = """
        SELECT job_id, source, role, company, location, job_link,
               direct_job_link, date_posted, is_remote, collected_at,
               matched_resume, match_score, sheets_synced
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

    def save_resume_embedding(
        self,
        *,
        resume_name: str,
        raw_text: str,
        embedding: Sequence[float],
    ) -> None:
        """Store or update vector embedding for a resume."""
        query = """
        INSERT INTO resume_embeddings (
            resume_name, raw_text, embedding_json, created_at
        )
        VALUES (?, ?, ?, datetime('now'))
        ON CONFLICT(resume_name) DO UPDATE SET
            raw_text = excluded.raw_text,
            embedding_json = excluded.embedding_json,
            created_at = excluded.created_at;
        """
        with get_connection(self._db_path) as conn:
            conn.execute(query, (resume_name, raw_text, json.dumps(list(embedding))))
            conn.commit()

    def get_resume_embeddings(self) -> list[dict[str, object]]:
        """Retrieve all cached resume embeddings."""
        query = (
            "SELECT id, resume_name, raw_text, embedding_json, created_at "
            "FROM resume_embeddings"
        )
        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query)
            results: list[dict[str, object]] = []
            for row in cursor.fetchall():
                data = dict(row)
                data["embedding"] = json.loads(str(data["embedding_json"]))
                results.append(data)
            return results

    def get_pending_sheets_jobs(
        self, min_score: float = 70.0
    ) -> list[dict[str, object]]:
        """Return jobs scoring >= min_score that have not been uploaded to Sheets."""
        query = """
        SELECT job_id, source, role, company, location, job_link,
               matched_resume, match_score, match_rationale, sheets_synced
        FROM raw_job_hunt
        WHERE match_score >= ? AND sheets_synced = 0
        ORDER BY match_score DESC;
        """
        with get_connection(self._db_path) as conn:
            cursor = conn.execute(query, (min_score,))
            return [dict(row) for row in cursor.fetchall()]

    def mark_sheets_synced(
        self,
        job_id: str,
        *,
        error: str | None = None,
    ) -> None:
        """Record whether Google Sheets upload succeeded or failed."""
        if error is None:
            query = """
            UPDATE raw_job_hunt
            SET sheets_synced = 1,
                sheets_synced_at = datetime('now'),
                sheets_error = NULL
            WHERE job_id = ?;
            """
            params: tuple[object, ...] = (job_id,)
        else:
            query = (
                "UPDATE raw_job_hunt "
                "SET sheets_synced = 0, sheets_error = ? "
                "WHERE job_id = ?;"
            )
            params = (error, job_id)

        with get_connection(self._db_path) as conn:
            conn.execute(query, params)
            conn.commit()
