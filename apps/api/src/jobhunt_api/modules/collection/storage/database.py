"""SQLite database connection and schema initialization for JobHunt."""

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS raw_job_hunt (
    job_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    role TEXT NOT NULL,
    company TEXT,
    location TEXT,
    job_link TEXT NOT NULL,
    direct_job_link TEXT,
    date_posted TEXT,
    description TEXT,
    is_remote INTEGER DEFAULT 0,
    collected_at TEXT NOT NULL,
    matched_resume TEXT,
    match_score REAL,
    match_rationale TEXT,
    sheets_synced INTEGER DEFAULT 0,
    sheets_synced_at TEXT,
    sheets_error TEXT
);

CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    level TEXT NOT NULL,
    source TEXT NOT NULL,
    message TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resume_embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resume_name TEXT UNIQUE NOT NULL,
    raw_text TEXT NOT NULL,
    embedding_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_collected_at
    ON raw_job_hunt(collected_at);
CREATE INDEX IF NOT EXISTS idx_jobs_sheets_sync
    ON raw_job_hunt(match_score, sheets_synced);
CREATE INDEX IF NOT EXISTS idx_logs_timestamp
    ON logs(timestamp);
"""


def init_database(db_path: Path | str) -> None:
    """Initialize SQLite database with WAL mode and required tables."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(SCHEMA_SQL)


@contextmanager
def get_connection(db_path: Path | str) -> Generator[sqlite3.Connection]:
    """Yield a configured SQLite connection with foreign keys and WAL mode."""
    path = Path(db_path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    try:
        yield conn
    finally:
        conn.close()
