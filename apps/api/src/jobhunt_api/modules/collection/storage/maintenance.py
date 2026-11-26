"""SQLite storage telemetry, retention purge, and file compaction helpers."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from .database import get_connection


def _measure_sqlite_footprint(db_file: Path) -> int:
    """Measure combined byte footprint of the database and WAL/SHM sidecars."""
    total = db_file.stat().st_size if db_file.exists() else 0
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{db_file}{suffix}")
        if sidecar.exists():
            total += sidecar.stat().st_size
    return total


def _run_vacuum(db_file: Path) -> None:
    """Truncate WAL and compact SQLite database file outside a transaction."""
    if not db_file.exists():
        return
    compact_conn = sqlite3.connect(str(db_file), isolation_level=None)
    try:
        compact_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        compact_conn.execute("VACUUM;")
    finally:
        compact_conn.close()


def _delete_expired_rows(db_file: Path, retention_days: int) -> tuple[int, int]:
    """Delete jobs and logs older than retention_days using SQLite julianday."""
    modifier = f"-{retention_days} days"
    with get_connection(db_file) as conn:
        purged_jobs = conn.execute(
            "DELETE FROM raw_job_hunt "
            "WHERE julianday(collected_at) < julianday('now', ?)",
            (modifier,),
        ).rowcount
        purged_logs = conn.execute(
            "DELETE FROM logs WHERE julianday(timestamp) < julianday('now', ?)",
            (modifier,),
        ).rowcount
        conn.commit()
    return int(purged_jobs), int(purged_logs)


def fetch_storage_stats(
    db_path: Path | str, *, retention_days: int = 20
) -> dict[str, int]:
    """Return local SQLite byte footprint and core table row counts."""
    db_file = Path(db_path)
    with get_connection(db_file) as conn:
        raw_count = int(conn.execute("SELECT COUNT(*) FROM raw_job_hunt").fetchone()[0])
        approved_count = int(
            conn.execute("SELECT COUNT(*) FROM ai_approved_jobs").fetchone()[0]
        )
        logs_count = int(conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0])
    return {
        "db_size_bytes": _measure_sqlite_footprint(db_file),
        "raw_jobs_count": raw_count,
        "approved_jobs_count": approved_count,
        "logs_count": logs_count,
        "retention_days": retention_days,
    }


def compact_and_purge_storage(
    db_path: Path | str, *, retention_days: int = 20
) -> dict[str, int]:
    """Delete rows older than retention_days and run SQLite VACUUM."""
    db_file = Path(db_path)
    size_before = _measure_sqlite_footprint(db_file)
    purged_jobs, purged_logs = _delete_expired_rows(db_file, retention_days)
    _run_vacuum(db_file)
    size_after = _measure_sqlite_footprint(db_file)
    return {
        "purged_jobs": purged_jobs,
        "purged_logs": purged_logs,
        "db_size_bytes_before": size_before,
        "db_size_bytes_after": size_after,
        "retention_days": retention_days,
    }


def run_startup_maintenance(
    db_path: Path | str, *, retention_days: int = 20
) -> tuple[int, int]:
    """Automatically delete >retention_days rows on boot and shrink if pruned."""
    db_file = Path(db_path)
    purged_jobs, purged_logs = _delete_expired_rows(db_file, retention_days)
    if purged_jobs > 0 or purged_logs > 0:
        _run_vacuum(db_file)
        with get_connection(db_file) as conn:
            conn.execute(
                "INSERT INTO logs (timestamp, level, source, message) "
                "VALUES (?, ?, ?, ?)",
                (
                    datetime.now(UTC).isoformat(),
                    "INFO",
                    "STORAGE",
                    f"Startup auto-cleanup purged {purged_jobs} jobs and "
                    f"{purged_logs} logs older than {retention_days} days.",
                ),
            )
            conn.commit()
    return purged_jobs, purged_logs
