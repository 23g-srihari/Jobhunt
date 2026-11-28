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
    ai_score INTEGER DEFAULT NULL,
    ai_remark TEXT DEFAULT NULL,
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

CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY,
    dedupe_key TEXT,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    type TEXT NOT NULL,
    action_route TEXT,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS search_profiles (
    profile_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    keywords_json TEXT NOT NULL,
    location TEXT NOT NULL,
    country_code TEXT NOT NULL DEFAULT 'india',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collection_state (
    unit_id TEXT PRIMARY KEY,
    state_json TEXT,
    retired INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scheduler_state (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    last_completed_slot_id TEXT,
    last_run_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scraper_alert_state (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    active INTEGER NOT NULL DEFAULT 0,
    sources_json TEXT NOT NULL DEFAULT '[]',
    title TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL DEFAULT '',
    triggered_at TEXT,
    acknowledged_at TEXT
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

CREATE TABLE IF NOT EXISTS user_profile (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    full_name TEXT NOT NULL DEFAULT '',
    avatar_url TEXT NOT NULL DEFAULT '',
    experiences_json TEXT NOT NULL DEFAULT '[]',
    education_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_security (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    pin_hash TEXT NOT NULL,
    pin_salt TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_approved_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT UNIQUE NOT NULL REFERENCES raw_job_hunt(job_id) ON DELETE CASCADE,
    matched_resume_slot INTEGER NOT NULL,
    matched_resume_name TEXT NOT NULL,
    match_score INTEGER NOT NULL CHECK(match_score BETWEEN 70 AND 100),
    experience_required_range TEXT NOT NULL DEFAULT 'Not specified',
    match_rationale TEXT NOT NULL,
    top_matching_skills TEXT NOT NULL DEFAULT '[]',
    critical_gaps TEXT NOT NULL DEFAULT '[]',
    salary_estimate TEXT NOT NULL DEFAULT 'Market Rate (Location not specified)',
    interview_prep_topics TEXT NOT NULL DEFAULT '[]',
    interview_rounds_json TEXT NOT NULL DEFAULT '[]',
    referral_message TEXT NOT NULL DEFAULT '',
    all_scores_json TEXT NOT NULL,
    pipeline_stage TEXT NOT NULL DEFAULT 'TAILORED',
    user_notes TEXT NOT NULL DEFAULT '',
    is_applied INTEGER DEFAULT 0,
    applied_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_token_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0.0,
    recorded_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_collected_at
    ON raw_job_hunt(collected_at);
CREATE INDEX IF NOT EXISTS idx_jobs_enrichment
    ON raw_job_hunt(enrichment_status);
CREATE INDEX IF NOT EXISTS idx_jobs_ai_status
    ON raw_job_hunt(ai_status);
CREATE INDEX IF NOT EXISTS idx_logs_timestamp
    ON logs(timestamp);
CREATE INDEX IF NOT EXISTS idx_notifications_created_at
    ON notifications(created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_notifications_dedupe
    ON notifications(dedupe_key) WHERE dedupe_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_approved_match_score
    ON ai_approved_jobs(match_score DESC);
CREATE INDEX IF NOT EXISTS idx_approved_created_at
    ON ai_approved_jobs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_approved_pipeline_stage
    ON ai_approved_jobs(pipeline_stage);
CREATE INDEX IF NOT EXISTS idx_ai_token_usage_recorded_at
    ON ai_token_usage(recorded_at DESC);
"""

_OBSOLETE_PROFILE_COLS = (
    "headline",
    "email",
    "phone",
    "location",
    "linkedin_url",
    "github_url",
    "portfolio_url",
    "leetcode_url",
)


def _drop_obsolete_profile_columns(conn: sqlite3.Connection) -> None:
    """Remove unused legacy identity columns from user_profile if present."""
    profile_cols = {
        row[1] for row in conn.execute("PRAGMA table_info(user_profile)").fetchall()
    }
    for col in _OBSOLETE_PROFILE_COLS:
        if col in profile_cols:
            conn.execute(f"ALTER TABLE user_profile DROP COLUMN {col}")


def _migrate_columns_if_missing(conn: sqlite3.Connection) -> None:
    """Safely apply schema additions to existing SQLite tables."""
    raw_cols = [
        row[1] for row in conn.execute("PRAGMA table_info(raw_job_hunt)").fetchall()
    ]
    if "ai_score" not in raw_cols:
        conn.execute(
            "ALTER TABLE raw_job_hunt ADD COLUMN ai_score INTEGER DEFAULT NULL"
        )
    if "ai_remark" not in raw_cols:
        conn.execute("ALTER TABLE raw_job_hunt ADD COLUMN ai_remark TEXT DEFAULT NULL")

    resume_cols = [
        row[1] for row in conn.execute("PRAGMA table_info(resumes)").fetchall()
    ]
    if "years_of_experience" not in resume_cols:
        conn.execute(
            "ALTER TABLE resumes ADD COLUMN years_of_experience "
            "REAL NOT NULL DEFAULT 0.0"
        )

    app_cols = [
        row[1] for row in conn.execute("PRAGMA table_info(ai_approved_jobs)").fetchall()
    ]
    migrations: list[tuple[str, str]] = [
        ("experience_required_range", "TEXT NOT NULL DEFAULT 'Not specified'"),
        ("top_matching_skills", "TEXT NOT NULL DEFAULT '[]'"),
        ("critical_gaps", "TEXT NOT NULL DEFAULT '[]'"),
        (
            "salary_estimate",
            "TEXT NOT NULL DEFAULT 'Market Rate (Location not specified)'",
        ),
        ("interview_prep_topics", "TEXT NOT NULL DEFAULT '[]'"),
        ("interview_rounds_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("referral_message", "TEXT NOT NULL DEFAULT ''"),
        ("pipeline_stage", "TEXT NOT NULL DEFAULT 'TAILORED'"),
        ("user_notes", "TEXT NOT NULL DEFAULT ''"),
    ]
    for col_name, col_def in migrations:
        if col_name not in app_cols:
            conn.execute(
                f"ALTER TABLE ai_approved_jobs ADD COLUMN {col_name} {col_def}"
            )
    if "pipeline_stage" not in app_cols:
        conn.execute(
            "UPDATE ai_approved_jobs SET pipeline_stage = 'APPLIED' "
            "WHERE is_applied = 1 AND pipeline_stage = 'TAILORED'"
        )
    token_cols = [
        row[1] for row in conn.execute("PRAGMA table_info(ai_token_usage)").fetchall()
    ]
    if "cost_usd" not in token_cols:
        conn.execute(
            "ALTER TABLE ai_token_usage ADD COLUMN cost_usd REAL NOT NULL DEFAULT 0.0"
        )
    if "cached_tokens" not in token_cols:
        conn.execute(
            "ALTER TABLE ai_token_usage ADD COLUMN cached_tokens "
            "INTEGER NOT NULL DEFAULT 0"
        )
    _drop_obsolete_profile_columns(conn)


def init_database(db_path: Path | str) -> None:
    """Initialize SQLite database with WAL mode and required tables."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(SCHEMA_SQL)
        _migrate_columns_if_missing(conn)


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
