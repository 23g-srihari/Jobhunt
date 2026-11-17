"""SQLite database connection and schema initialization for JobHunt."""

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;
PRAGMA foreign_keys = ON;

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
    enrichment_status TEXT NOT NULL DEFAULT 'PENDING',
    enriched_at TEXT,
    ai_status TEXT NOT NULL DEFAULT 'PENDING',
    ai_evaluated_at TEXT,
    is_remote INTEGER DEFAULT 0,
    collected_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    level TEXT NOT NULL,
    source TEXT NOT NULL,
    message TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resumes (
    slot INTEGER PRIMARY KEY CHECK(slot BETWEEN 1 AND 4),
    custom_name TEXT NOT NULL,
    years_of_experience REAL NOT NULL DEFAULT 0.0,
    file_name TEXT NOT NULL,
    raw_markdown TEXT NOT NULL,
    char_count INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_approved_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT UNIQUE NOT NULL REFERENCES raw_job_hunt(job_id) ON DELETE CASCADE,
    matched_resume_slot INTEGER NOT NULL,
    matched_resume_name TEXT NOT NULL,
    match_score INTEGER NOT NULL CHECK(match_score BETWEEN 70 AND 100),
    match_rationale TEXT NOT NULL,
    all_scores_json TEXT NOT NULL,
    is_applied INTEGER DEFAULT 0,
    applied_at TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_collected_at
    ON raw_job_hunt(collected_at);
CREATE INDEX IF NOT EXISTS idx_jobs_enrichment
    ON raw_job_hunt(enrichment_status);
CREATE INDEX IF NOT EXISTS idx_jobs_ai_status
    ON raw_job_hunt(ai_status);
CREATE INDEX IF NOT EXISTS idx_logs_timestamp
    ON logs(timestamp);
CREATE INDEX IF NOT EXISTS idx_approved_match_score
    ON ai_approved_jobs(match_score DESC);
CREATE INDEX IF NOT EXISTS idx_approved_created_at
    ON ai_approved_jobs(created_at DESC);
"""


def init_database(db_path: Path | str) -> None:
    """Initialize SQLite database with WAL mode and required tables."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(SCHEMA_SQL)
        columns = [
            row[1] for row in conn.execute("PRAGMA table_info(resumes)").fetchall()
        ]
        if "years_of_experience" not in columns:
            conn.execute(
                "ALTER TABLE resumes ADD COLUMN years_of_experience "
                "REAL NOT NULL DEFAULT 0.0"
            )


@contextmanager
def get_connection(db_path: Path | str) -> Generator[sqlite3.Connection]:
    """Yield a configured SQLite connection with foreign keys and WAL mode."""
    path = Path(db_path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()
